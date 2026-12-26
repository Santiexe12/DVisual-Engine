#!/usr/bin/env python3
"""Sonidos extra (latido, multi-bajas, logros, animales) y el tema musical de Zombodia.

Uso: python3 tools/generar_extras.py
  -> audio/sfx/heartbeat.wav, multi_2..4.wav, achievement.wav, gallina.wav, perro.wav, pajaros.wav
  -> audio/tema.ogg  (menú, pantallas de carga y celebraciones; necesita ffmpeg)
"""
import os, subprocess, tempfile, wave
import numpy as np
from generar_sonidos import SR, OUT, rng, t_axis, noise, filt, band, decay, sine, saw, at, save, bell

ROOT = os.environ["EDIE_OUTPUT"]


def make_heartbeat():
    d = 0.6
    x = np.zeros(int(SR * d))
    for start, amp in ((0.0, 1.0), (0.17, 0.7)):
        t = t_axis(0.22)
        thump = sine(t, 62, 38, 2.0) * decay(t, 0.06, 0.004) * amp
        thump += filt(noise(0.22), lo=180) * decay(t, 0.03) * 0.4 * amp
        x = at(x, start, thump)
    save("heartbeat", np.tanh(x * 1.6))


def make_multis():
    # Golpe + acorde que sube: doble, triple, carnicería.
    chords = {2: [440, 554], 3: [440, 554, 659], 4: [330, 440, 554, 659, 880]}
    for n, notes in chords.items():
        d = 0.5 + 0.15 * n
        t = t_axis(d)
        x = sine(t, 90, 40, 2.0) * decay(t, 0.09) * 1.2
        x += filt(noise(d), lo=4000) * decay(t, 0.04) * 0.5
        for k, f in enumerate(notes):
            start = 0.04 * k
            tt = t_axis(d - start)
            tone = saw(tt, f, f * 1.01, harmonics=6) * decay(tt, 0.35, 0.01) * 0.35
            x = at(x, start, tone)
        if n == 4:
            x += filt(noise(d), lo=900) * decay(t, 0.25) * 0.6   # rugido del público
        save("multi_%d" % n, np.tanh(x * 1.4))


def make_achievement():
    d = 1.3
    x = np.zeros(int(SR * d))
    for k, f in enumerate([523, 659, 784, 1047]):
        t = t_axis(d - 0.09 * k)
        x = at(x, 0.09 * k, bell(t, f, 0.5) * 0.5)
    save("achievement", x)


def make_animals():
    # Gallina: varios "cocó" agudos y nasales.
    d = 0.9
    x = np.zeros(int(SR * d))
    for k in range(4):
        t = t_axis(0.12)
        f0 = rng.uniform(700, 950) * (1.3 if k == 3 else 1.0)
        cluck = band(saw(t, f0, f0 * 0.8, harmonics=12), 600, 3500) * decay(t, 0.05, 0.005)
        x = at(x, 0.13 * k + rng.uniform(0, 0.04), cluck)
    save("gallina", np.tanh(x * 2.0))
    # Perro: dos ladridos.
    d = 0.7
    x = np.zeros(int(SR * d))
    for k in range(2):
        t = t_axis(0.18)
        bark = band(saw(t, 420, 260, harmonics=14), 300, 2500) * decay(t, 0.06, 0.006)
        bark += band(noise(0.18), 500, 3000) * decay(t, 0.03) * 0.5
        x = at(x, 0.28 * k, bark)
    save("perro", np.tanh(x * 2.2))
    # Pájaros: aleteo y piar.
    d = 1.2
    t = t_axis(d)
    flutter = band(noise(d), 300, 2000) * (0.5 + 0.5 * np.sin(2 * np.pi * 22 * t)) ** 4 * decay(t, 0.5, 0.01)
    x = flutter * 0.8
    for k in range(5):
        tt = t_axis(0.08)
        f = rng.uniform(2800, 4200)
        x = at(x, rng.uniform(0.0, 0.9), sine(tt, f, f * 1.3) * decay(tt, 0.03, 0.003) * 0.4)
    save("pajaros", np.tanh(x * 1.5))


# --- Tema musical -----------------------------------------------------------------------

BPM = 112
BEAT = 60.0 / BPM
# Re menor: progresión épica de arcade (i - VI - III - VII).
CHORDS = [(62, 65, 69), (58, 62, 65), (65, 69, 72), (60, 64, 67)]
BASS = [38, 34, 41, 36]
MELODY = [  # (nota midi o None, duración en tiempos) por compás
    [(74, 1), (72, 0.5), (74, 0.5), (77, 1), (76, 1)],
    [(74, 1.5), (70, 0.5), (72, 1), (74, 1)],
    [(77, 1), (76, 0.5), (77, 0.5), (81, 1), (79, 1)],
    [(76, 2), (74, 1), (None, 1)],
    [(74, 0.5), (74, 0.5), (77, 1), (79, 1), (81, 1)],
    [(82, 1.5), (81, 0.5), (79, 1), (77, 1)],
    [(81, 1), (79, 1), (77, 1), (76, 1)],
    [(74, 3), (None, 1)],
]


def midi(n):
    return 440.0 * 2 ** ((n - 69) / 12.0)


def tone(f, d, kind="saw", tau=None):
    t = t_axis(d)
    if kind == "saw":
        x = saw(t, f, harmonics=8)
    elif kind == "square":
        ph = np.cumsum(np.full(len(t), f)) / SR
        x = np.sign(np.sin(2 * np.pi * ph)) * 0.4 + np.sin(2 * np.pi * ph) * 0.3
    else:
        x = np.sin(2 * np.pi * f * t)
    env = np.clip(t / 0.01, 0, 1) * np.clip((d - t) / 0.03, 0, 1)
    if tau:
        env *= np.exp(-t / tau)
    return x * env


def make_theme():
    bars = 32
    bar_len = 4 * BEAT
    total = bars * bar_len
    mix = np.zeros(int(SR * total) + SR)
    for bar in range(bars):
        start = bar * bar_len
        c = CHORDS[bar % 4]
        section = bar // 8          # 0 intro, 1 tema, 2 tema fuerte, 3 puente y vuelta
        # Pad (acorde sostenido).
        for n in c:
            pad = tone(midi(n), bar_len, "saw") * 0.06
            mix = at(mix, start, filt(pad, lo=1800))
        # Bajo: corcheas que empujan.
        if section >= 1 or bar >= 4:
            for k in range(8):
                note = BASS[bar % 4] + (12 if k % 4 == 3 else 0)
                mix = at(mix, start + k * BEAT / 2, filt(tone(midi(note), BEAT / 2 * 0.9, "saw", 0.25), lo=700) * 0.32)
        # Arpegio.
        if section >= 1:
            arp = list(c) + [c[0] + 12]
            for k in range(16):
                n = arp[k % 4] + 12
                mix = at(mix, start + k * BEAT / 4, filt(tone(midi(n), BEAT / 4 * 0.8, "square", 0.08), lo=3000) * 0.05)
        # Melodía (secciones 1 y 2; la 3 la toca una octava abajo).
        if section >= 1:
            phrase = MELODY[bar % 8]
            pos = 0.0
            for note, beats in phrase:
                if note is not None:
                    n = note - (12 if section == 3 and bar % 8 < 4 else 0)
                    d = beats * BEAT * 0.95
                    lead = tone(midi(n), d, "saw", 0.9) * 0.12
                    vib = 1.0 + 0.004 * np.sin(2 * np.pi * 5.5 * t_axis(d))
                    mix = at(mix, start + pos * BEAT, filt(lead * vib, lo=4200) * (1.3 if section == 2 else 1.0))
                pos += beats
        # Batería.
        for k in range(4):
            beat_t = start + k * BEAT
            if section >= 1 or bar >= 6:
                t = t_axis(0.3)
                kick = sine(t, 110, 40, 3.0) * decay(t, 0.12, 0.002) * 0.7
                mix = at(mix, beat_t, kick)
            if (section >= 1) and k % 2 == 1:
                t = t_axis(0.25)
                snare = band(noise(0.25), 900, 6000) * decay(t, 0.07) * 0.32 + sine(t, 190, 160) * decay(t, 0.05) * 0.2
                mix = at(mix, beat_t, snare)
            if section >= 2:
                for h in range(2):
                    t = t_axis(0.06)
                    hat = filt(noise(0.06), hi=7000) * decay(t, 0.015) * 0.12
                    mix = at(mix, beat_t + h * BEAT / 2, hat)
        if bar % 8 == 7:   # redoble al final de cada parte
            for k in range(8):
                t = t_axis(0.12)
                mix = at(mix, start + 2 * BEAT + k * BEAT / 4, band(noise(0.12), 900, 6000) * decay(t, 0.05) * 0.18 * (k + 2) / 9)
    mix = mix[: int(SR * total)]
    # Un poco de eco para que suene más grande.
    delay = int(SR * BEAT * 0.75)
    echo = np.zeros_like(mix)
    echo[delay:] = mix[:-delay] * 0.22
    mix = mix + echo
    mix = np.tanh(mix / np.max(np.abs(mix)) * 1.5) * 0.85
    data = (mix * 32767).astype(np.int16)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        path = tmp.name
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(data.tobytes())
    out = os.path.join(ROOT, "tema.ogg")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-c:a", "libvorbis", "-q:a", "4", out], check=True)
    os.remove(path)
    print("   tema.ogg %.1fs" % total)


def main():
    os.makedirs(OUT, exist_ok=True)
    make_heartbeat(); make_multis(); make_achievement(); make_animals()
    make_theme()


if __name__ == "__main__":
    main()
