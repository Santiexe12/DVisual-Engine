# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded MP4 decoder and native PCM output for the in-process guide view.

FFmpeg is the application's existing private, licensed media runtime. No
external player, system codecs, media package, or network is used for playback.
"""
from __future__ import annotations

from dataclasses import dataclass
import ctypes as ct
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import wave

WIDTH, HEIGHT, FPS, RATE = 320, 180, 12, 24000
FRAME_BYTES = WIDTH * HEIGHT * 3
MAX_SECONDS = 16
MAX_FRAMES = FPS * MAX_SECONDS


@dataclass(frozen=True)
class Decoded:
    frames: bytes
    pcm: bytes

    @property
    def count(self):
        return len(self.frames) // FRAME_BYTES

    @property
    def duration(self):
        return self.count / FPS

    def frame(self, index):
        i = min(max(0, index), self.count - 1) * FRAME_BYTES
        return self.frames[i:i + FRAME_BYTES]


def ffmpeg_path():
    import bundled_runtime as runtime
    candidate = runtime.RUNTIME / "media" / "bin" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if candidate.is_file():
        return str(candidate)
    if not runtime.active():
        # Development checkout only. Packaged users always use the private runtime.
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
    raise FileNotFoundError("FFmpeg interno no disponible / internal FFmpeg unavailable")


def decode(path, cancel, executable=None):
    """Decode one short verified guide MP4 off the UI thread, at panel resolution."""
    path = Path(path)
    if not path.is_file() or path.suffix.lower() != ".mp4":
        raise ValueError("Expected local guide MP4")
    if cancel.is_set():
        raise InterruptedError
    with tempfile.TemporaryDirectory(prefix="dvisual-guide-decode-") as temp:
        video, audio = Path(temp) / "frames.rgb", Path(temp) / "sound.wav"
        vf = (f"fps={FPS},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
              f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=white,format=rgb24")
        args = [str(executable or ffmpeg_path()), "-nostdin", "-hide_banner", "-loglevel", "error",
                "-threads", "1", "-i", str(path), "-filter_threads", "1",
                "-map", "0:v:0", "-an", "-sn", "-vf", vf, "-t", str(MAX_SECONDS),
                "-threads", "1", "-f", "rawvideo", str(video),
                "-map", "0:a:0", "-vn", "-sn", "-ac", "1", "-ar", str(RATE),
                "-t", str(MAX_SECONDS), "-c:a", "pcm_s16le", str(audio)]
        with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            deadline = time.monotonic() + 25
            try:
                while True:
                    if cancel.is_set():
                        raise InterruptedError
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Tutorial decode timed out")
                    try:
                        _, err = proc.communicate(timeout=.15)
                        break
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
            if proc.returncode:
                raise ValueError("MP4 decode: " + err.decode("utf-8", "replace")[-240:])
        size = video.stat().st_size
        if not 0 < size <= MAX_FRAMES * FRAME_BYTES or size % FRAME_BYTES:
            raise ValueError("Invalid guide video frame count")
        with wave.open(str(audio), "rb") as snd:
            if (snd.getnchannels(), snd.getsampwidth(), snd.getframerate()) != (1, 2, RATE):
                raise ValueError("Invalid guide audio format")
            if not 0 < snd.getnframes() <= MAX_SECONDS * RATE:
                raise ValueError("Invalid guide audio duration")
            pcm = snd.readframes(snd.getnframes())
        if cancel.is_set():
            raise InterruptedError
        return Decoded(video.read_bytes(), pcm)


def _bind(lib, name, args, result=ct.c_int):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = args, result
    return fn


class BackendUnavailable(OSError):
    pass


def _pulse(pcm, cancel):
    """PulseAudio protocol; modern PipeWire also supplies this interface."""
    try:
        lib = ct.CDLL("libpulse-simple.so.0")
    except OSError as error:
        raise BackendUnavailable(str(error)) from error
    class Spec(ct.Structure):
        _fields_ = [("format", ct.c_int), ("rate", ct.c_uint32), ("channels", ct.c_uint8)]
    class Attr(ct.Structure):
        _fields_ = [(k, ct.c_uint32) for k in ("maxlength", "tlength", "prebuf", "minreq", "fragsize")]
    ptr = ct.c_void_p
    error = ct.c_int()
    create = _bind(lib, "pa_simple_new", [ct.c_char_p, ct.c_char_p, ct.c_int, ct.c_char_p,
                   ct.c_char_p, ct.POINTER(Spec), ptr, ct.POINTER(Attr), ct.POINTER(ct.c_int)], ptr)
    write = _bind(lib, "pa_simple_write", [ptr, ptr, ct.c_size_t, ct.POINTER(ct.c_int)])
    flush = _bind(lib, "pa_simple_flush", [ptr, ct.POINTER(ct.c_int)])
    drain = _bind(lib, "pa_simple_drain", [ptr, ct.POINTER(ct.c_int)])
    free = _bind(lib, "pa_simple_free", [ptr], None)
    # PA_SAMPLE_S16LE = 3; PA_STREAM_PLAYBACK = 1.
    spec = Spec(3, RATE, 1)
    attr = Attr(0xffffffff, RATE * 2 // 8, 0xffffffff, 0xffffffff, 0xffffffff)
    handle = create(None, b"DVisual Engine", 1, None, b"Guide", ct.byref(spec), None,
                    ct.byref(attr), ct.byref(error))
    if not handle:
        raise BackendUnavailable("PulseAudio output unavailable")
    try:
        for i in range(0, len(pcm), RATE // 10 * 2):
            if cancel.is_set():
                break
            chunk = pcm[i:i + RATE // 10 * 2]
            buf = ct.create_string_buffer(chunk)
            if write(handle, buf, len(chunk), ct.byref(error)) < 0:
                raise OSError("PulseAudio playback failed")
        (flush if cancel.is_set() else drain)(handle, ct.byref(error))
    finally:
        free(handle)


def _alsa(pcm, cancel):
    """Fallback for distributions that use ALSA without a PulseAudio server."""
    lib = ct.CDLL("libasound.so.2")
    ptr = ct.c_void_p
    handle = ptr()
    open_ = _bind(lib, "snd_pcm_open", [ct.POINTER(ptr), ct.c_char_p, ct.c_int, ct.c_int])
    params = _bind(lib, "snd_pcm_set_params", [ptr, ct.c_int, ct.c_int, ct.c_uint,
                                            ct.c_uint, ct.c_int, ct.c_uint])
    write = _bind(lib, "snd_pcm_writei", [ptr, ptr, ct.c_ulong], ct.c_long)
    recover = _bind(lib, "snd_pcm_recover", [ptr, ct.c_int, ct.c_int])
    drain = _bind(lib, "snd_pcm_drain", [ptr])
    drop = _bind(lib, "snd_pcm_drop", [ptr])
    close = _bind(lib, "snd_pcm_close", [ptr])
    if open_(ct.byref(handle), b"default", 0, 0) < 0:
        raise OSError("ALSA output unavailable")
    try:
        # SND_PCM_FORMAT_S16_LE=2, SND_PCM_ACCESS_RW_INTERLEAVED=3.
        if params(handle, 2, 3, 1, RATE, 1, 100000) < 0:
            raise OSError("ALSA format unavailable")
        pos = 0
        while pos < len(pcm) and not cancel.is_set():
            chunk = pcm[pos:pos + RATE // 10 * 2]
            buf = ct.create_string_buffer(chunk)
            frames = write(handle, buf, len(chunk) // 2)
            if frames < 0:
                if recover(handle, int(frames), 1) < 0:
                    raise OSError("ALSA playback failed")
                cancel.wait(.015)
            elif frames:
                pos += int(frames) * 2
            else:
                cancel.wait(.015)
        (drop if cancel.is_set() else drain)(handle)
    finally:
        close(handle)


def _windows(pcm, cancel):
    # Existing WinMM implementation in Voice Studio, using a short private WAV.
    from voice_core.backend.win_audio import WaveOut
    with tempfile.TemporaryDirectory(prefix="dvisual-guide-audio-") as temp:
        path = Path(temp) / "audio.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        if cancel.is_set():
            return
        player = WaveOut(path, 100)
        try:
            while player.thread.is_alive() and not cancel.wait(.02):
                pass
            if player.error:
                raise player.error
        finally:
            player.stop()


def native_audio(pcm, cancel):
    if not pcm or cancel.is_set():
        return
    if os.name == "nt":
        _windows(pcm, cancel)
        return
    try:
        _pulse(pcm, cancel)
    except BackendUnavailable:
        if not cancel.is_set():
            _alsa(pcm, cancel)


class Audio:
    """One cancellable native-audio worker per panel; never waits on GUI thread."""
    def __init__(self):
        self.cancel = threading.Event()
        self.thread = None
        self.device_lock = threading.Lock()
        self.error = None
        self.generation = 0

    def stop(self):
        self.cancel.set()
        self.generation += 1

    def play(self, decoded, position):
        self.stop()
        self.cancel = event = threading.Event()
        generation = self.generation
        self.error = None
        started = time.monotonic()
        def run():
            # A chain of rapid pause/play calls must never bypass an older
            # native worker that is still releasing a blocked audio device.
            if event.is_set():return
            if not self.device_lock.acquire(timeout=1.2):
                if generation == self.generation and not event.is_set():
                    self.error = "Audio device busy"
                return
            try:
                if event.is_set():return
                offset = max(0, int((position + time.monotonic() - started) * RATE)) * 2
                native_audio(decoded.pcm[offset:], event)
            except (OSError, RuntimeError, ImportError) as error:
                if generation == self.generation and not event.is_set():
                    self.error = str(error)
            finally:
                self.device_lock.release()
        self.thread = threading.Thread(target=run, name="DVisualGuideAudio", daemon=True)
        self.thread.start()
