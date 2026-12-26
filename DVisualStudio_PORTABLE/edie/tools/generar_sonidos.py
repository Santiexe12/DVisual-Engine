"""Genera los efectos de sonido de prototipo de Zombodia (síntesis, sin grabaciones).

Uso (desde la carpeta del proyecto):  python3 tools/generar_sonidos.py
Crea los .wav en audio/sfx/. Para usar tus propios sonidos, copia un archivo con el mismo
nombre (.ogg, .mp3 o .wav) en esa carpeta: el .ogg/.mp3 tiene prioridad sobre el .wav.
"""
import os
import wave
import numpy as np

SR = 44100
rng = np.random.default_rng(7)
OUT = os.environ["EDIE_OUTPUT"]


# --- herramientas -------------------------------------------------------------------

def t_axis(duration):
    return np.arange(int(SR * duration)) / SR


def noise(duration):
    return rng.uniform(-1.0, 1.0, int(SR * duration))


def filt(x, lo=None, hi=None):
    """Filtro por FFT: `lo` corta lo agudo (pasa-bajos), `hi` corta lo grave (pasa-altos)."""
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / SR)
    gain = np.ones_like(freqs)
    if lo:
        gain *= 1.0 / np.sqrt(1.0 + (freqs / lo) ** 4)
    if hi:
        gain *= 1.0 - 1.0 / np.sqrt(1.0 + (freqs / hi) ** 4)
    return np.fft.irfft(spec * gain, len(x))


def band(x, low, high):
    return filt(filt(x, lo=high), hi=low)


def decay(t, tau, attack=0.002):
    env = np.exp(-t / tau)
    if attack > 0:
        env *= np.clip(t / attack, 0.0, 1.0)
    return env


def sweep(t, f0, f1, curve=1.0):
    """Frecuencia que va de f0 a f1 (curve>1 = cambia rápido al principio)."""
    k = (t / t[-1]) ** (1.0 / curve) if t[-1] > 0 else t
    freq = f0 + (f1 - f0) * k
    return np.cumsum(freq) / SR * 2.0 * np.pi


def sine(t, f0, f1=None, curve=1.0):
    return np.sin(sweep(t, f0, f1 if f1 else f0, curve))


def saw(t, f0, f1=None, curve=1.0, harmonics=10):
    ph = sweep(t, f0, f1 if f1 else f0, curve)
    out = np.zeros_like(t)
    for h in range(1, harmonics + 1):
        out += np.sin(ph * h) / h
    return out * 0.6


def pad(x, length):
    out = np.zeros(int(SR * length))
    out[: min(len(x), len(out))] = x[: len(out)]
    return out


def at(sound, start, x):
    """Suma el sonido x dentro de `sound` a partir de `start` segundos."""
    i = int(SR * start)
    n = min(len(x), len(sound) - i)
    if n > 0:
        sound[i : i + n] += x[:n]
    return sound


def save(name, x, peak=0.9, fade=True):
    x = np.asarray(x, dtype=np.float64)
    top = np.max(np.abs(x))
    if top > 0:
        x = x / top * peak
    if fade:
        n = int(SR * 0.006)
        x[-n:] *= np.linspace(1.0, 0.0, n)
    data = (np.clip(x, -1.0, 1.0) * 32767).astype(np.int16)
    path = os.path.join(OUT, name + ".wav")
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(data.tobytes())
    print("  ", name, "%.2fs" % (len(x) / SR))


# --- armas ---------------------------------------------------------------------------

def make_shoot():
    d = 0.5
    t = t_axis(d)
    crack = band(noise(d), 700, 7000) * decay(t, 0.035, 0.0005)
    boom = sine(t, 170, 45, 3.0) * decay(t, 0.09)
    body = filt(noise(d), lo=1800) * decay(t, 0.12)
    tail = filt(noise(d), lo=700) * decay(t, 0.22) * 0.35
    x = crack * 1.0 + boom * 1.2 + body * 0.6 + tail
    x = np.tanh(x * 1.6)
    save("shoot", x)


def make_impact():
    d = 0.18
    t = t_axis(d)
    x = band(noise(d), 900, 6000) * decay(t, 0.03, 0.0005)
    x += sine(t, 2600, 1500) * decay(t, 0.05) * 0.3
    x += filt(noise(d), lo=500) * decay(t, 0.05) * 0.5
    save("impact", x)


def make_bash():
    d = 0.32
    t = t_axis(d)
    env = np.sin(np.clip(t / d, 0, 1) * np.pi) ** 1.5
    x = band(noise(d), 250, 2800) * env
    save("bash", x)


def make_bash_hit():
    d = 0.3
    t = t_axis(d)
    x = sine(t, 130, 45, 2.0) * decay(t, 0.1) * 1.2
    x += filt(noise(d), lo=1100) * decay(t, 0.06)
    save("bash_hit", np.tanh(x * 1.4))


# --- zombis --------------------------------------------------------------------------

def vocal(d, f0, f1, vibrato=5.0, depth=0.04, lo=800, rasp=0.5, tau=None, attack=0.05):
    """Gruñido: diente de sierra con vibrato, filtrado, con aire áspero."""
    t = t_axis(d)
    f_vib = np.linspace(f0, f1, len(t)) * (1.0 + depth * np.sin(2 * np.pi * vibrato * t))
    ph = np.cumsum(f_vib) / SR * 2 * np.pi
    x = sum(np.sin(ph * h) / h for h in range(1, 14)) * 0.6
    x = filt(x, lo=lo)
    breath = filt(noise(d), lo=lo * 1.4) * (0.5 + 0.5 * np.sin(2 * np.pi * 28 * t)) * rasp
    env = np.clip(t / attack, 0, 1) * (np.exp(-t / tau) if tau else np.sin(np.clip(t / d, 0, 1) * np.pi) ** 0.7)
    return (x + breath) * env


def make_zombie_hurt():
    x = vocal(0.3, 150, 85, vibrato=9, depth=0.05, lo=900, rasp=0.5, tau=0.12, attack=0.01)
    t = t_axis(0.3)
    x += filt(noise(0.3), lo=600) * decay(t, 0.05) * 0.5
    save("zombie_hurt", np.tanh(x * 1.3))


def make_zombie_die():
    d = 1.4
    x = vocal(d, 135, 45, vibrato=6, depth=0.07, lo=750, rasp=0.7, attack=0.04)
    t = t_axis(d)
    thud = sine(t, 85, 35, 2.0) * decay(t, 0.1)
    x = x * 0.9
    x = at(x, 0.95, thud[: int(SR * 0.4)] * 1.2)
    save("zombie_die", np.tanh(x * 1.3))


def make_zombie_attack():
    d = 0.45
    t = t_axis(d)
    x = vocal(d, 100, 190, vibrato=11, depth=0.08, lo=1400, rasp=1.0, attack=0.02)
    swipe = band(noise(d), 300, 2500) * np.sin(np.clip(t / d, 0, 1) * np.pi) * 0.5
    save("zombie_attack", np.tanh((x + swipe) * 1.5))


def make_zombie_groans():
    for i in range(1, 4):
        f0 = rng.uniform(75, 115)
        d = rng.uniform(1.1, 1.7)
        x = vocal(d, f0, f0 * rng.uniform(0.6, 0.85), vibrato=rng.uniform(3, 6), depth=0.06,
                  lo=rng.uniform(550, 800), rasp=0.8, attack=0.25)
        save("zombie_groan_%d" % i, np.tanh(x * 1.2))


def make_boss_roar():
    d = 2.0
    t = t_axis(d)
    x = vocal(d, 68, 38, vibrato=4, depth=0.05, lo=900, rasp=1.0, attack=0.15)
    x2 = vocal(d, 135, 80, vibrato=7, depth=0.04, lo=1200, rasp=0.8, attack=0.12) * 0.5
    rumble = filt(noise(d), lo=180) * np.sin(np.clip(t / d, 0, 1) * np.pi) * 1.2
    save("boss_roar", np.tanh((x + x2 + rumble) * 2.0))


def make_boss_die():
    d = 3.0
    t = t_axis(d)
    x = vocal(d, 75, 28, vibrato=5, depth=0.08, lo=800, rasp=1.0, attack=0.05)
    rumble = filt(noise(d), lo=200) * decay(t, 1.0) * 1.2
    x = x * 0.9 + rumble
    thud = sine(t_axis(0.6), 70, 25, 2.0) * decay(t_axis(0.6), 0.2)
    x = at(x, 1.8, thud * 1.5)
    save("boss_die", np.tanh(x * 1.8))


# --- jugador -------------------------------------------------------------------------

def make_player_hurt():
    d = 0.4
    t = t_axis(d)
    x = sine(t, 95, 50, 2.0) * decay(t, 0.09) * 1.2
    x += filt(noise(d), lo=1300) * decay(t, 0.06)
    x += vocal(d, 190, 120, vibrato=8, depth=0.04, lo=900, rasp=0.2, tau=0.14, attack=0.01) * 0.7
    save("player_hurt", np.tanh(x * 1.3))


def make_player_die():
    d = 2.0
    t = t_axis(d)
    x = sine(t, 75, 28, 1.5) * decay(t, 0.7) * 1.2
    x += filt(noise(d), lo=500) * decay(t, 0.35) * 0.7
    x += vocal(d, 170, 70, vibrato=6, depth=0.06, lo=800, rasp=0.3, tau=0.4, attack=0.01) * 0.6
    thud = sine(t_axis(0.5), 60, 25, 2.0) * decay(t_axis(0.5), 0.12)
    x = at(x, 0.7, thud)
    save("player_die", np.tanh(x * 1.4))


def make_steps():
    for i in range(1, 5):
        d = 0.22
        t = t_axis(d)
        cutoff = rng.uniform(700, 1300)
        x = filt(noise(d), lo=cutoff) * decay(t, 0.035, 0.001)
        x += sine(t, rng.uniform(85, 110), 55, 2.0) * decay(t, 0.05) * 0.9
        x += band(noise(d), 1500, 4500) * decay(t, 0.012, 0.0005) * 0.25   # grano de la piedra
        save("step_%d" % i, x)


def make_slide():
    d = 0.9
    t = t_axis(d)
    env = np.clip(t / 0.05, 0, 1) * np.exp(-t / 0.5)
    x = band(noise(d), 200, 2600) * env * (0.7 + 0.3 * np.sin(2 * np.pi * 14 * t))
    x += filt(noise(d), lo=300) * env * 0.6
    save("slide", x)


def make_land():
    d = 0.35
    t = t_axis(d)
    x = sine(t, 110, 40, 2.0) * decay(t, 0.1) * 1.2
    x += filt(noise(d), lo=800) * decay(t, 0.07)
    save("land", np.tanh(x * 1.3))


# --- objetos y entorno ---------------------------------------------------------------

def bell(t, f, tau):
    return (sine(t, f) + 0.4 * sine(t, f * 2.01) + 0.2 * sine(t, f * 3.02)) * decay(t, tau, 0.003)


def make_pickup():
    d = 0.5
    x = np.zeros(int(SR * d))
    x = at(x, 0.0, bell(t_axis(0.35), 660, 0.12))
    x = at(x, 0.09, bell(t_axis(0.4), 990, 0.14))
    save("pickup", x)


def make_pickup_skull():
    d = 1.0
    t = t_axis(d)
    trem = 0.75 + 0.25 * np.sin(2 * np.pi * 9 * t)
    x = sine(t, 380, 1100, 0.6) * decay(t, 0.5, 0.02) * trem
    x += sine(t, 570, 1650, 0.6) * decay(t, 0.4, 0.02) * trem * 0.5
    x += filt(noise(d), hi=3000) * decay(t, 0.25) * 0.08
    save("pickup_skull", x)


def make_skull_place():
    d = 1.2
    t = t_axis(d)
    x = sine(t, 95, 50, 2.0) * decay(t, 0.12) * 1.3
    x += filt(noise(d), lo=900) * decay(t, 0.05) * 0.6
    x = at(x, 0.05, bell(t_axis(1.1), 523, 0.5) * 0.6)
    x = at(x, 0.05, bell(t_axis(1.1), 784, 0.4) * 0.35)
    save("skull_place", np.tanh(x * 1.2))


def make_pit_open():
    d = 4.0
    t = t_axis(d)
    env = np.clip(t / 0.4, 0, 1) * np.clip((d - t) / 0.8, 0, 1)
    x = filt(noise(d), lo=260) * (0.6 + 0.4 * np.sin(2 * np.pi * 7 * t)) * env * 1.4
    x += sine(t, 38, 30) * env * 0.9
    x += band(noise(d), 120, 900) * (0.5 + 0.5 * np.sin(2 * np.pi * 3.3 * t)) * env * 0.5
    for start in rng.uniform(0.3, 3.4, 9):
        n = int(SR * 0.12)
        crack = band(noise(0.12), 500, 4500) * decay(t_axis(0.12), 0.03, 0.0005)
        x = at(x, start, crack * 0.5)
    save("pit_open", np.tanh(x * 1.4))


def grind(d):
    t = t_axis(d)
    env = np.clip(t / 0.15, 0, 1) * np.clip((d - t) / 0.25, 0, 1)
    x = filt(noise(d), lo=520) * (0.55 + 0.45 * np.sin(2 * np.pi * 11 * t)) * env
    x += band(noise(d), 100, 700) * env * 0.7
    x += sine(t, 55) * env * 0.4
    return x


def make_gate():
    d = 1.4
    x = grind(d)
    thud = sine(t_axis(0.5), 80, 35, 2.0) * decay(t_axis(0.5), 0.14)
    thud += filt(noise(0.5), lo=900) * decay(t_axis(0.5), 0.07) * 0.8
    x = at(x, 1.05, thud * 1.6)
    save("gate_close", np.tanh(x * 1.3))
    save("gate_open", np.tanh(grind(1.4) * 1.4))


def make_wall_break():
    d = 1.0
    t = t_axis(d)
    x = filt(noise(d), lo=3200) * decay(t, 0.22, 0.001)
    x += sine(t, 90, 35, 2.5) * decay(t, 0.18) * 1.2
    for start in rng.uniform(0.08, 0.7, 10):
        click = band(noise(0.06), 800, 5500) * decay(t_axis(0.06), 0.012, 0.0005)
        x = at(x, start, click * rng.uniform(0.2, 0.5))
    save("wall_break", np.tanh(x * 1.5))


def make_fireball():
    d = 0.6
    t = t_axis(d)
    env = np.sin(np.clip(t / d, 0, 1) * np.pi) ** 0.8
    x = band(noise(d), 300, 2500) * env
    x += sine(t, 180, 520, 1.0) * env * (0.7 + 0.3 * np.sin(2 * np.pi * 22 * t)) * 0.5
    save("fireball", x)


def make_fireball_hit():
    d = 0.35
    t = t_axis(d)
    x = filt(noise(d), lo=2800) * decay(t, 0.1, 0.001)
    x += sine(t, 320, 90, 2.0) * decay(t, 0.12) * 0.9
    save("fireball_hit", np.tanh(x * 1.3))


def make_ui():
    d = 0.07
    t = t_axis(d)
    save("ui_hover", sine(t, 1800, 2400) * decay(t, 0.02, 0.001) + band(noise(d), 3000, 8000) * decay(t, 0.008) * 0.3)
    d = 0.25
    t = t_axis(d)
    x = sine(t, 140, 70, 2.0) * decay(t, 0.05) + bell(t, 880, 0.06) * 0.5
    x += band(noise(d), 1500, 6000) * decay(t, 0.01, 0.0005) * 0.4
    save("ui_click", x)


def make_eyes():
    d = 0.35
    t = t_axis(d)
    x = band(noise(d), 300, 2200) * decay(t, 0.07, 0.002) * (0.5 + 0.5 * np.sin(2 * np.pi * 38 * t))
    x += sine(t, 420, 140, 2.0) * decay(t, 0.08) * 0.7
    save("eye_hurt", np.tanh(x * 1.5))

    d = 1.4
    t = t_axis(d)
    x = vocal(d, 280, 55, vibrato=14, depth=0.1, lo=1700, rasp=0.9, attack=0.02)
    for start in rng.uniform(0.05, 1.1, 6):
        blob = band(noise(0.1), 200, 1500) * decay(t_axis(0.1), 0.025, 0.001)
        x = at(x, start, blob * 0.8)
    save("eye_die", np.tanh(x * 1.4))

    d = 0.5
    t = t_axis(d)
    x = vocal(d, 520, 950, vibrato=30, depth=0.05, lo=4200, rasp=1.0, attack=0.01)
    x += band(noise(d), 2000, 7000) * np.sin(np.clip(t / d, 0, 1) * np.pi) * 0.3
    save("eye_attack", np.tanh(x * 1.6))

    d = 1.0
    t = t_axis(d)
    x = filt(noise(d), lo=2500) * decay(t, 0.3, 0.01)
    x += sine(t, 85, 40, 2.0) * decay(t, 0.15) * 0.8
    for start in rng.uniform(0.15, 0.85, 8):
        n = 0.05
        bubble = sine(t_axis(n), rng.uniform(400, 900), rng.uniform(900, 1500)) * decay(t_axis(n), 0.015, 0.002)
        x = at(x, start, bubble * 0.4)
    save("eye_emerge", x)


def make_analog():
    d = 0.45
    n = int(SR * d)
    x = np.zeros(n)
    i = 0
    while i < n:
        hold = int(rng.integers(8, 120))
        x[i:i + hold] = rng.uniform(-1, 1)
        i += hold
    t = t_axis(d)
    x = x * 0.7 + np.sign(np.sin(2 * np.pi * 60 * t)) * 0.25 * (rng.uniform(0, 1, n) > 0.3)
    x *= np.clip(t / 0.01, 0, 1) * np.clip((d - t) / 0.05, 0, 1)
    save("glitch", filt(x, lo=6000))

    d = 1.2
    t = t_axis(d)
    x = band(noise(d), 600, 6000) * decay(t, 0.02, 0.0005) * 1.2
    x += sine(t, 70, 30, 2.0) * decay(t, 0.25) * 1.2
    x = at(x, 0.05, grind(0.9) * 0.8)
    save("statue_twitch", np.tanh(x * 1.5))

    # Ambiente del mar rojo: zumbido grave con batido, viento y gemidos metálicos lejanos.
    loop = 16.0
    d = loop + 1.0
    t = t_axis(d)
    x = np.sin(2 * np.pi * 41.0 * t) * 0.5 + np.sin(2 * np.pi * 61.5 * t) * 0.35
    x += np.sin(2 * np.pi * 41.25 * t) * 0.3
    wind = filt(noise(d), lo=500) * (0.6 + 0.4 * np.sin(2 * np.pi * t / 8.0))
    x += wind * 0.9
    for start in (3.0, 10.5):
        g = 2.6
        tg = t_axis(g)
        groan = saw(tg, 190, 120, 1.0, 6) * np.sin(np.clip(tg / g, 0, 1) * np.pi) ** 2
        x = at(x, start, filt(groan, lo=900) * 0.35)
    n_loop = int(SR * loop)
    n_fade = int(SR * 1.0)
    out = x[:n_loop].copy()
    ramp = np.linspace(0.0, 1.0, n_fade)
    out[:n_fade] = x[:n_fade] * ramp + x[n_loop:n_loop + n_fade] * (1.0 - ramp)
    save("ambient_surface", out, peak=0.7, fade=False)


def make_jump():
    d = 0.35
    t = t_axis(d)
    env = np.clip(t / 0.03, 0, 1) * np.exp(-t / 0.1)
    x = band(noise(d), 400, 3000) * env                      # roce de ropa / aire
    x += filt(noise(d), lo=350) * decay(t, 0.04) * 0.8         # empuje del pie
    x += sine(t, 120, 70, 2.0) * decay(t, 0.03) * 0.5
    save("jump", x)


def make_countdown():
    d = 0.25
    t = t_axis(d)
    x = bell(t, 1320, 0.05) * 0.8 + sine(t, 90, 60, 2.0) * decay(t, 0.04) * 0.6
    save("countdown_tick", x)
    d = 2.2
    t = t_axis(d)
    x = sine(t, 55, 38, 1.5) * decay(t, 0.9, 0.01) * 1.2
    x += filt(noise(d), lo=400) * decay(t, 0.5, 0.01) * 0.8
    x += bell(t, 220, 0.8) * 0.4 + bell(t, 330, 0.7) * 0.25
    x += band(noise(d), 1500, 6000) * decay(t, 0.04, 0.001) * 0.3
    save("match_start", np.tanh(x * 1.3))


def make_parkour_meteors():
    # Silbido del meteorito al caer (baja de tono) con rugido de fuego.
    d = 1.7
    t = t_axis(d)
    env = np.clip(t / 0.3, 0, 1)
    x = sine(t, 1800, 300, 0.7) * env * 0.35
    x += filt(noise(d), lo=900) * env * np.linspace(0.3, 1.0, len(t))
    x += band(noise(d), 2000, 6000) * env * 0.15
    save("meteor_whistle", x)

    # Impacto: explosión grave + salpicadura de agua.
    d = 2.2
    t = t_axis(d)
    x = sine(t, 70, 25, 2.0) * decay(t, 0.35, 0.002) * 1.4
    x += filt(noise(d), lo=2200) * decay(t, 0.25, 0.001) * 1.2
    x += filt(noise(d), lo=400) * decay(t, 0.9, 0.01) * 0.8
    splash = band(noise(d), 800, 7000) * decay(t, 0.5, 0.02) * (0.6 + 0.4 * np.sin(2 * np.pi * 30 * t))
    x = at(x, 0.05, splash * 0.7)
    save("meteor_impact", np.tanh(x * 1.6))

    # Plataforma de impulso: zumbido que sube + golpe de aire.
    d = 0.6
    t = t_axis(d)
    x = sine(t, 180, 900, 0.6) * decay(t, 0.25, 0.005) * 0.7
    x += band(noise(d), 500, 4000) * decay(t, 0.15, 0.002) * 0.8
    x += sine(t, 90, 50, 2.0) * decay(t, 0.06) * 0.8
    save("jump_pad", x)

    # Pilar que se agrieta antes de hundirse.
    d = 1.0
    t = t_axis(d)
    x = band(noise(d), 700, 6000) * decay(t, 0.03, 0.0005) * 1.2
    x = at(x, 0.08, grind(0.9) * 0.9)
    for start in rng.uniform(0.05, 0.5, 5):
        crack = band(noise(0.05), 1000, 6000) * decay(t_axis(0.05), 0.01, 0.0005)
        x = at(x, start, crack * 0.6)
    save("pillar_crack", np.tanh(x * 1.4))


def make_final():
    # Gran Gema: acorde mágico que sube.
    d = 2.0
    x = np.zeros(int(SR * d))
    for k, f in enumerate([523, 659, 784, 1046, 1318]):
        x = at(x, k * 0.09, bell(t_axis(1.6), f, 0.6) * 0.5)
    t = t_axis(d)
    x += sine(t, 260, 520, 0.8) * decay(t, 0.8, 0.05) * 0.3
    save("gem_pickup", x)

    # Restauración del mundo: oleada luminosa grave que se abre.
    d = 4.5
    t = t_axis(d)
    env = np.clip(t / 0.4, 0, 1) * np.exp(-t / 1.8)
    x = (sine(t, 110) + 0.6 * sine(t, 165) + 0.4 * sine(t, 220) + 0.3 * sine(t, 330)) * env
    x += band(noise(d), 2000, 9000) * env * 0.15
    x += filt(noise(d), lo=300) * decay(t, 0.6, 0.01) * 0.6
    for k, f in enumerate([880, 1108, 1318, 1760]):
        x = at(x, 0.6 + k * 0.25, bell(t_axis(2.0), f, 0.8) * 0.25)
    save("world_restore", np.tanh(x * 0.9))

    # Bosque: viento suave y pájaros (16 s en bucle).
    loop = 16.0
    d = loop + 1.0
    t = t_axis(d)
    x = filt(noise(d), lo=700) * (0.5 + 0.3 * np.sin(2 * np.pi * t / 8.0)) * 0.35
    for start in rng.uniform(0.0, loop, 26):
        n = rng.integers(2, 5)
        f0 = rng.uniform(2500, 4200)
        for j in range(n):
            dur = rng.uniform(0.06, 0.14)
            tc = t_axis(dur)
            chirp = sine(tc, f0 * rng.uniform(0.9, 1.1), f0 * rng.uniform(1.15, 1.5), 1.0)
            chirp *= np.sin(np.clip(tc / dur, 0, 1) * np.pi)
            x = at(x, start + j * (dur + 0.04), chirp * rng.uniform(0.15, 0.35))
    n_loop = int(SR * loop)
    n_fade = int(SR * 1.0)
    out = x[:n_loop].copy()
    ramp = np.linspace(0.0, 1.0, n_fade)
    out[:n_fade] = x[:n_fade] * ramp + x[n_loop:n_loop + n_fade] * (1.0 - ramp)
    save("forest_birds", out, peak=0.6, fade=False)

    # Bici de palos: chirrido de madera y timbre (muy digno).
    d = 0.35
    t = t_axis(d)
    squeak = sine(t, 900, 1400, 1.0) * (1 + 0.3 * np.sin(2 * np.pi * 45 * t))
    x = squeak * np.sin(np.clip(t / d, 0, 1) * np.pi) * 0.6
    x += band(noise(d), 1200, 4000) * decay(t, 0.05) * 0.3
    save("bike_creak", x)
    d = 1.0
    t = t_axis(d)
    save("bike_bell", bell(t, 2350, 0.35) + bell(t, 2350 * 1.5, 0.25) * 0.4)


# --- soldados de la Gran Torre ---------------------------------------------------------

def make_soldiers():
    # Quejido corto (voz humana grave, menos áspera que los zombis).
    d = 0.45
    t = t_axis(d)
    x = vocal(d, 150, 105, vibrato=7, depth=0.03, lo=1100, rasp=0.25, tau=0.16, attack=0.01)
    x += filt(noise(d), lo=900) * decay(t, 0.05) * 0.4
    save("soldier_hurt", np.tanh(x * 1.4))
    # Grito que se apaga y golpe de armadura contra el suelo.
    d = 1.3
    t = t_axis(d)
    x = vocal(d, 170, 80, vibrato=6, depth=0.05, lo=1000, rasp=0.3, tau=0.35, attack=0.01)
    clank = (bell(t_axis(0.6), 820, 0.12) + bell(t_axis(0.6), 1130, 0.09)) * 0.35
    thud = sine(t_axis(0.4), 80, 35, 2.0) * decay(t_axis(0.4), 0.1)
    x = at(x, 0.55, clank + np.pad(thud, (0, len(clank) - len(thud))))
    save("soldier_die", np.tanh(x * 1.3))
    # Espada: silbido y golpe.
    d = 0.35
    t = t_axis(d)
    swish = band(noise(d), 1800, 7000) * np.sin(np.clip(t / 0.16, 0, 1) * np.pi) * 0.7
    hit = at(np.zeros(len(t)), 0.13, filt(noise(0.2), lo=1500) * decay(t_axis(0.2), 0.04) * 1.2)
    save("sword_hit", swish + hit)
    # Lanza: empuje grave y seco.
    swish = band(noise(d), 700, 3000) * np.sin(np.clip(t / 0.12, 0, 1) * np.pi) * 0.8
    hit = at(np.zeros(len(t)), 0.1, sine(t_axis(0.25), 140, 60, 2.0) * decay(t_axis(0.25), 0.06) * 1.2)
    save("spear_thrust", swish + hit)
    # Escudo de bronce: golpe metálico con resonancia.
    d = 0.9
    t = t_axis(d)
    x = bell(t, 430, 0.35) * 0.6 + bell(t, 677, 0.25) * 0.4 + bell(t, 1210, 0.12) * 0.3
    x += filt(noise(d), lo=3000) * decay(t, 0.02) * 0.8
    save("shield_block", np.tanh(x * 1.5))
    # Arco: cuerda que vibra y flecha que sale.
    d = 0.5
    t = t_axis(d)
    string = sine(t, 180, 150) * decay(t, 0.07) * 0.9
    whoosh = band(noise(d), 1500, 5000) * decay(t, 0.15, 0.03) * 0.5
    save("bow_shot", string + whoosh)
    # Flecha que se clava.
    d = 0.3
    t = t_axis(d)
    x = sine(t, 260, 120, 2.0) * decay(t, 0.05) + band(noise(d), 800, 4000) * decay(t, 0.02) * 0.6
    x += sine(t, 95) * decay(t, 0.12) * 0.3 * np.sin(2 * np.pi * 30 * t)
    save("arrow_hit", x)


def make_rider():
    # Relincho: voz aguda con vibrato rápido que sube y baja.
    d = 1.2
    t = t_axis(d)
    f = 520 + 380 * np.sin(np.clip(t / d, 0, 1) * np.pi) ** 0.6
    f *= 1.0 + 0.09 * np.sin(2 * np.pi * 14 * t)
    phase = np.cumsum(f) / SR * 2 * np.pi
    x = sum(np.sin(phase * k) / k for k in range(1, 7))
    x = band(x, 300, 3500) * np.sin(np.clip(t / d, 0, 1) * np.pi) ** 0.5 * decay(t, 0.8, 0.05)
    x += band(noise(d), 800, 3000) * 0.15 * decay(t, 0.6)
    save("horse_neigh", np.tanh(x * 2.0))
    # Casco contra la tierra.
    d = 0.18
    t = t_axis(d)
    x = sine(t, 120, 55, 2.0) * decay(t, 0.03) + filt(noise(d), lo=900) * decay(t, 0.015) * 0.7
    save("hoof", x)
    # Golpe de maza del jinete.
    d = 0.6
    t = t_axis(d)
    x = sine(t, 90, 40, 2.0) * decay(t, 0.12) * 1.4 + filt(noise(d), lo=2000) * decay(t, 0.04)
    x += bell(t, 610, 0.1) * 0.25
    save("rider_hit", np.tanh(x * 1.6))


def make_villagers():
    # Azada que se clava en la tierra.
    d = 0.3
    t = t_axis(d)
    x = filt(noise(d), lo=700) * decay(t, 0.05) * 1.2 + sine(t, 110, 60, 2.0) * decay(t, 0.05) * 0.6
    save("hoe", x)
    # Sobresalto corto (aire, sin grito).
    d = 0.5
    t = t_axis(d)
    x = band(noise(d), 600, 2500) * decay(t, 0.18, 0.03) * 0.8
    x += vocal(d, 260, 330, vibrato=6, depth=0.03, lo=1400, rasp=0.15, tau=0.12, attack=0.02) * 0.5
    save("villager_gasp", np.tanh(x * 1.4))


def click(dur, lo_f, hi_f, tau, gain=1.0):
    """Golpe metálico corto (piezas del arma)."""
    t = t_axis(dur)
    return band(noise(dur), lo_f, hi_f) * decay(t, tau, 0.0005) * gain


def make_guns():
    # Mini Uzi: disparo seco, agudo y corto (suena bien en ráfaga muy rápida).
    d = 0.28
    t = t_axis(d)
    x = band(noise(d), 1200, 9000) * decay(t, 0.018, 0.0003) * 1.1
    x += sine(t, 260, 90, 3.0) * decay(t, 0.035) * 0.9
    x += filt(noise(d), lo=2500) * decay(t, 0.06) * 0.4
    x += click(d, 3000, 8000, 0.006, 0.5)
    save("uzi_shot", np.tanh(x * 2.0))
    # Escopeta: estampido grave con cola larga.
    d = 1.1
    t = t_axis(d)
    x = band(noise(d), 500, 6000) * decay(t, 0.05, 0.0005) * 1.2
    x += sine(t, 110, 30, 3.0) * decay(t, 0.18) * 1.6
    x += filt(noise(d), lo=900) * decay(t, 0.3) * 0.7
    x += filt(noise(d), lo=400) * decay(t, 0.55) * 0.35
    save("shotgun_shot", np.tanh(x * 1.8))
    # Corredera: atrás (cla) y adelante (clac).
    d = 0.5
    x = np.zeros(int(SR * d))
    x = at(x, 0.0, click(0.12, 800, 5000, 0.025, 1.0) + sine(t_axis(0.12), 420, 300) * decay(t_axis(0.12), 0.02) * 0.4)
    x = at(x, 0.2, click(0.15, 600, 6000, 0.03, 1.3) + sine(t_axis(0.15), 300, 180) * decay(t_axis(0.15), 0.03) * 0.6)
    save("shotgun_pump", x)
    # Cargador fuera, dentro, palanca.
    d = 0.35
    x = click(d, 700, 4000, 0.04, 1.0) + filt(noise(d), lo=600) * decay(t_axis(d), 0.06) * 0.4
    save("reload_out", x)
    d = 0.3
    x = click(d, 900, 6000, 0.02, 1.2) + sine(t_axis(d), 520, 400) * decay(t_axis(d), 0.03) * 0.5
    save("reload_in", x)
    d = 0.4
    x = np.zeros(int(SR * d))
    x = at(x, 0.0, click(0.1, 1500, 7000, 0.012, 0.8))
    x = at(x, 0.09, click(0.2, 700, 6000, 0.03, 1.3) + sine(t_axis(0.2), 380, 250) * decay(t_axis(0.2), 0.04) * 0.5)
    save("reload_slap", x)
    # Cartucho entrando en la escopeta.
    d = 0.25
    x = click(d, 600, 3500, 0.03, 1.0) + sine(t_axis(d), 300, 200) * decay(t_axis(d), 0.03) * 0.4
    save("shell_insert", x)
    # Cambio de arma: tela y metal.
    d = 0.35
    t = t_axis(d)
    x = band(noise(d), 300, 2500) * np.sin(np.clip(t / 0.2, 0, 1) * np.pi) * 0.5
    x = at(x, 0.18, click(0.15, 1000, 6000, 0.02, 0.9))
    save("weapon_switch", x)
    # Casquillo que rebota en el suelo.
    d = 0.4
    x = np.zeros(int(SR * d))
    for k, (start, f) in enumerate([(0.0, 5200), (0.09, 4800), (0.16, 5000)]):
        x = at(x, start, bell(t_axis(0.08), f, 0.02) * (0.8 - k * 0.22))
    save("shell_drop", x)
    # Gatillo sin balas.
    save("dry_fire", click(0.12, 1500, 6000, 0.008, 1.0))


def make_shop_and_events():
    # Compra: caja registradora y campanita.
    d = 0.8
    x = np.zeros(int(SR * d))
    x = at(x, 0.0, click(0.1, 800, 5000, 0.02, 0.8))
    x = at(x, 0.08, bell(t_axis(0.6), 1320, 0.25) * 0.8)
    x = at(x, 0.2, bell(t_axis(0.6), 1760, 0.3) * 0.7)
    save("buy", x)
    # Sin dinero: zumbido grave doble.
    d = 0.45
    x = np.zeros(int(SR * d))
    for start in (0.0, 0.2):
        x = at(x, start, saw(t_axis(0.15), 140, 120, harmonics=6) * decay(t_axis(0.15), 0.08) * 0.8)
    save("no_money", filt(x, lo=1500))
    # Caer a la lava: siseo y crepitar.
    d = 1.2
    t = t_axis(d)
    x = band(noise(d), 2000, 9000) * decay(t, 0.35, 0.01) * 0.8
    x += filt(noise(d), lo=500) * decay(t, 0.25) * 0.9
    crackle = (rng.uniform(0, 1, len(t)) > 0.9985).astype(float) * rng.uniform(0.5, 1.0, len(t))
    x += filt(crackle, hi=1500) * decay(t, 0.6) * 3.0
    save("lava_burn", np.tanh(x * 1.5))
    # Bocina de evento: dos notas metálicas graves.
    d = 1.4
    x = np.zeros(int(SR * d))
    x = at(x, 0.0, saw(t_axis(0.5), 196, 196, harmonics=8) * decay(t_axis(0.5), 0.35, 0.02))
    x = at(x, 0.45, saw(t_axis(0.9), 262, 255, harmonics=8) * decay(t_axis(0.9), 0.5, 0.02))
    save("event_horn", np.tanh(filt(x, lo=2400) * 1.4))
    # Combo: sube (tres notas rápidas) / se rompe (nota que cae).
    d = 0.4
    x = np.zeros(int(SR * d))
    for k, f in enumerate([880, 1175, 1568]):
        x = at(x, k * 0.06, bell(t_axis(0.25), f, 0.08) * 0.7)
    save("combo_up", x)
    d = 0.5
    t = t_axis(d)
    save("combo_break", sine(t, 600, 180, 0.6) * decay(t, 0.18) * 0.7 + band(noise(d), 300, 2000) * decay(t, 0.05) * 0.2)
    # Caja: golpe contra el suelo / apertura.
    d = 0.9
    t = t_axis(d)
    x = sine(t, 90, 40, 2.0) * decay(t, 0.15) * 1.4 + filt(noise(d), lo=1200) * decay(t, 0.12) * 0.8
    x = at(x, 0.05, click(0.3, 400, 3000, 0.06, 0.6))
    save("crate_land", np.tanh(x * 1.3))
    d = 0.7
    x = np.zeros(int(SR * d))
    x = at(x, 0.0, click(0.2, 500, 3500, 0.05, 0.9))
    for k, f in enumerate([660, 990, 1320]):
        x = at(x, 0.1 + k * 0.07, bell(t_axis(0.4), f, 0.15) * 0.5)
    save("crate_open", x)


def make_spawns():
    # Chillido que baja desde el cielo (voladores en picado).
    d = 1.4
    t = t_axis(d)
    x = vocal(d, 900, 380, vibrato=11, depth=0.08, lo=3500, rasp=0.5, tau=0.6, attack=0.05) * 0.8
    x += band(noise(d), 1500, 6000) * np.clip(t / 1.0, 0, 1) * decay(t, 0.9) * 0.4
    save("sky_screech", np.tanh(x * 1.5))
    # Borbotón de lava (reptantes que emergen).
    d = 1.0
    t = t_axis(d)
    x = sine(t, 70, 35, 2.0) * decay(t, 0.25, 0.02) * 1.2
    for start in (0.0, 0.12, 0.27, 0.4):
        x = at(x, start, sine(t_axis(0.15), 180, 90) * decay(t_axis(0.15), 0.05) * 0.7)
    x += filt(noise(d), lo=700) * decay(t, 0.3) * 0.6
    save("lava_burst", np.tanh(x * 1.4))
    # Grito de guerra de varios soldados.
    d = 1.3
    x = np.zeros(int(SR * d))
    for k, (f0, f1, start) in enumerate([(160, 120, 0.0), (190, 140, 0.06), (140, 105, 0.12)]):
        x = at(x, start, vocal(1.0, f0, f1, vibrato=6, depth=0.04, lo=1300, rasp=0.35, tau=0.5, attack=0.04))
    save("war_cry", np.tanh(x * 1.2))


def make_trojan():
    # Madera vieja que cruje (el caballo de Troya rodando).
    d = 0.9
    t = t_axis(d)
    f = 90 + 40 * np.sin(2 * np.pi * 3.0 * t)
    ph = np.cumsum(f) / SR * 2 * np.pi
    pulses = (np.sin(ph) > 0.92).astype(float)
    x = band(pulses + noise(d) * 0.05, 300, 2500) * np.sin(np.clip(t / d, 0, 1) * np.pi)
    x += sine(t, 70, 55) * decay(t, 0.4, 0.05) * 0.3
    save("wood_creak", np.tanh(x * 2.5))
    # Trampilla: cerrojo, bisagra que chirría y golpe de madera.
    d = 1.0
    x = np.zeros(int(SR * d))
    x = at(x, 0.0, click(0.12, 800, 5000, 0.02, 0.9))
    hinge = saw(t_axis(0.45), 420, 260, harmonics=6) * np.sin(np.linspace(0, np.pi, int(SR * 0.45))) * 0.35
    x = at(x, 0.08, filt(hinge, lo=3000))
    x = at(x, 0.5, sine(t_axis(0.4), 110, 50, 2.0) * decay(t_axis(0.4), 0.09) * 1.2
        + filt(noise(0.4), lo=1200) * decay(t_axis(0.4), 0.06) * 0.6)
    save("trapdoor", np.tanh(x * 1.4))


def make_crowd():
    # Gente celebrando: varias voces que gritan "¡eh!" y aplausos.
    d = 2.6
    x = np.zeros(int(SR * d))
    for k in range(9):
        f0 = rng.uniform(170, 330)
        start = rng.uniform(0.0, 0.9)
        x = at(x, start, vocal(rng.uniform(0.5, 0.9), f0, f0 * rng.uniform(1.05, 1.3), vibrato=6, depth=0.03,
            lo=2200, rasp=0.15, tau=0.35, attack=0.02) * rng.uniform(0.4, 0.8))
    claps = np.zeros(int(SR * d))
    for k in range(60):
        start = rng.uniform(0.2, 2.4)
        claps = at(claps, start, band(noise(0.03), 900, 5000) * decay(t_axis(0.03), 0.006, 0.0005) * rng.uniform(0.3, 0.8))
    save("crowd_cheer", np.tanh((x + claps * 0.7) * 1.3))


def make_finale():
    # Destello del arma antes de atacar (aviso).
    d = 0.35
    t = t_axis(d)
    save("glint", bell(t, 2600, 0.08) * 0.6 + bell(t, 3900, 0.05) * 0.3)
    # Fuego artificial: silbido que sube y estallido con chisporroteo.
    d = 1.8
    t = t_axis(d)
    x = np.zeros(len(t))
    whistle = sine(t_axis(0.5), 900, 2400) * np.linspace(0.1, 0.5, int(SR * 0.5))
    x = at(x, 0.0, whistle)
    boom = sine(t_axis(0.8), 90, 40, 2.0) * decay(t_axis(0.8), 0.18) * 1.4 + filt(noise(0.8), lo=1500) * decay(t_axis(0.8), 0.12)
    x = at(x, 0.5, boom)
    crackle = (rng.uniform(0, 1, int(SR * 1.2)) > 0.997).astype(float)
    x = at(x, 0.6, band(crackle, 2000, 8000) * decay(t_axis(1.2), 0.5) * 3.0)
    save("firework", np.tanh(x * 1.3))


def main():
    os.makedirs(OUT, exist_ok=True)
    print("Generando sonidos en", os.path.normpath(OUT))
    make_shoot(); make_impact(); make_bash(); make_bash_hit()
    make_zombie_hurt(); make_zombie_die(); make_zombie_attack(); make_zombie_groans()
    make_boss_roar(); make_boss_die()
    make_player_hurt(); make_player_die(); make_steps(); make_slide(); make_land()
    make_pickup(); make_pickup_skull(); make_skull_place(); make_pit_open(); make_gate()
    make_wall_break(); make_fireball(); make_fireball_hit(); make_ui()
    make_eyes(); make_analog(); make_jump(); make_countdown()
    make_parkour_meteors(); make_final(); make_soldiers(); make_rider(); make_villagers()
    make_guns(); make_shop_and_events(); make_spawns(); make_trojan(); make_crowd(); make_finale()
    print("Listo.")


if __name__ == "__main__":
    main()
