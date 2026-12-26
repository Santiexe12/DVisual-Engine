"""Genera las texturas de La Fortaleza (sin bordes: se repiten sin costuras).

    python tools/generar_texturas_fortaleza.py

Escribe en assets/texturas/: fortaleza_muro, fortaleza_suelo, fortaleza_madera,
fortaleza_tejado, fortaleza_yeso (y sus _normal). Si las sustituyes por las tuyas con
el mismo nombre, el juego usa las tuyas.
"""
import os
import numpy as np
from PIL import Image

N = 512
OUT = os.environ["EDIE_OUTPUT"]
rng = np.random.default_rng(42)


def tile_noise(scale, octaves=4):
    """Ruido suave que se repite sin costuras."""
    total = np.zeros((N, N))
    amp = 1.0
    for o in range(octaves):
        cells = scale * 2 ** o
        grid = rng.random((cells, cells))
        y = np.linspace(0, cells, N, endpoint=False)
        y0 = np.floor(y).astype(int)
        f = y - y0
        f = f * f * (3 - 2 * f)
        y1 = (y0 + 1) % cells
        a = grid[y0][:, y0] * (1 - f)[None, :] + grid[y0][:, y1] * f[None, :]
        b = grid[y1][:, y0] * (1 - f)[None, :] + grid[y1][:, y1] * f[None, :]
        total += amp * (a * (1 - f)[:, None] + b * f[:, None])
        amp *= 0.5
    total -= total.min()
    return total / total.max()


def normal_map(height, strength=4.0):
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * strength
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * strength
    n = np.dstack([-dx, -dy, np.ones_like(height)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return ((n * 0.5 + 0.5) * 255).astype(np.uint8)


def save(name, rgb, height=None, strength=4.0):
    img = np.clip(rgb, 0, 1)
    Image.fromarray((img * 255).astype(np.uint8)).save(os.path.join(OUT, name + ".png"))
    if height is not None:
        Image.fromarray(normal_map(height, strength)).save(os.path.join(OUT, name + "_normal.png"))
    print("ok", name)


yy, xx = np.mgrid[0:N, 0:N]


def muro():
    """Sillares de piedra clara: hiladas de bloques con junta de mortero."""
    rows = 8
    rh = N // rows
    height = np.zeros((N, N))
    color = np.zeros((N, N, 3))
    grain = tile_noise(16)
    for r in range(rows):
        widths = []
        total = 0
        while total < N:
            w = int(rng.integers(rh * 1.2, rh * 2.4))
            widths.append(w)
            total += w
        widths[-1] -= total - N
        offset = int(rng.integers(0, N))
        x = 0
        for w in widths:
            tint = 0.72 + rng.random() * 0.22
            warm = rng.random() * 0.06
            xs = (np.arange(x, x + w) + offset) % N
            ys = np.arange(r * rh, (r + 1) * rh)
            ey = np.minimum(ys - r * rh, (r + 1) * rh - 1 - ys)
            ex = np.minimum(np.arange(w), w - 1 - np.arange(w))
            edge = np.minimum(ey[:, None], ex[None, :]).astype(float)
            bevel = np.clip(edge / 6.0, 0, 1)
            block = np.ix_(ys, xs)
            height[block] = bevel * (0.85 + 0.15 * grain[block])
            base = np.array([tint + warm, tint * 0.95 + warm * 0.5, tint * 0.86])
            color[block] = base * (0.82 + 0.18 * grain[block])[..., None]
            x += w
    mortar = height < 0.05
    color[mortar] = [0.36, 0.33, 0.3]
    dirt = tile_noise(4)
    color *= (0.85 + 0.15 * dirt)[..., None]
    save("fortaleza_muro", color, height, 5.0)


def suelo():
    """Empedrado: cantos redondeados con hierba y tierra en las juntas."""
    count = 150
    pts = rng.random((count, 2)) * N
    d1 = np.full((N, N), 1e9)
    d2 = np.full((N, N), 1e9)
    owner = np.zeros((N, N), int)
    for i, (px, py) in enumerate(pts):
        dx = np.abs(xx - px)
        dx = np.minimum(dx, N - dx)
        dy = np.abs(yy - py)
        dy = np.minimum(dy, N - dy)
        d = np.sqrt(dx * dx + dy * dy)
        closer = d < d1
        d2 = np.where(closer, d1, np.minimum(d2, d))
        owner = np.where(closer, i, owner)
        d1 = np.where(closer, d, d1)
    edge = d2 - d1
    height = np.clip(edge / 10.0, 0, 1) ** 0.6
    shade = rng.random(count)[owner]
    grain = tile_noise(24)
    stone = 0.55 + 0.3 * shade + 0.1 * grain
    color = np.dstack([stone * 1.0, stone * 0.95, stone * 0.88])
    gap = edge < 2.5
    moss = tile_noise(6) > 0.55
    color[gap] = [0.3, 0.26, 0.2]
    color[gap & moss] = [0.27, 0.38, 0.17]
    save("fortaleza_suelo", color, height, 6.0)


def madera():
    """Tablones con veta y clavos."""
    planks = 8
    pw = N // planks
    grain = tile_noise(4, 3)
    color = np.zeros((N, N, 3))
    height = np.ones((N, N))
    for p in range(planks):
        xs = slice(p * pw, (p + 1) * pw)
        tone = 0.75 + rng.random() * 0.3
        stretch = rng.random() * 40
        v = np.sin((yy[:, xs] * 0.05 + grain[:, xs] * 25 + stretch)) * 0.5 + 0.5
        base = np.array([0.55, 0.37, 0.21]) * tone
        color[:, xs] = base * (0.8 + 0.25 * v)[..., None]
        height[:, xs] = 0.8 + 0.2 * v
        cut = int(rng.integers(0, N))
        color[cut:cut + 3, xs] *= 0.5
        height[cut:cut + 3, xs] = 0.2
        for nail_y in (cut + 14, (cut + N // 2) % N):
            for nx in (p * pw + 8, (p + 1) * pw - 9):
                rr = (xx - nx) ** 2 + (yy - nail_y % N) ** 2 < 9
                color[rr] = [0.2, 0.2, 0.22]
        color[:, p * pw:p * pw + 2] *= 0.35
        height[:, p * pw:p * pw + 2] = 0.0
    save("fortaleza_madera", color, height, 3.0)


def tejado():
    """Tejas rojas en hileras escalonadas (cada teja con borde redondeado)."""
    rows, cols = 10, 8
    th, tw = N // rows, N // cols
    color = np.zeros((N, N, 3))
    height = np.zeros((N, N))
    grain = tile_noise(12)
    for r in range(rows):
        shift = (tw // 2) * (r % 2)
        for c in range(cols):
            x0 = c * tw + shift
            tint = 0.8 + rng.random() * 0.25
            xs = (np.arange(x0, x0 + tw)) % N
            ys = np.arange(r * th, (r + 1) * th)
            u = (np.arange(tw) - tw / 2) / (tw / 2)
            v = (ys - r * th) / th
            round_bottom = np.clip(1 - u ** 2, 0, 1)[None, :]
            h = (0.4 + 0.6 * v[:, None]) * np.sqrt(round_bottom)
            visible = v[:, None] < 0.45 + 0.55 * np.sqrt(round_bottom)
            h = np.where(visible, h, 0.0)
            block = np.ix_(ys, xs)
            height[block] = np.maximum(height[block], h)
            base = np.array([0.72, 0.25, 0.14]) * tint
            col = base * (0.55 + 0.45 * h)[..., None] * (0.9 + 0.1 * grain[block])[..., None]
            color[block] = np.where(visible[..., None], col, color[block])
    color[height < 0.02] = [0.25, 0.08, 0.05]
    save("fortaleza_tejado", color, height, 5.0)


def yeso():
    """Enlucido claro de las plantas altas, con manchas y desconchones."""
    n1 = tile_noise(8)
    n2 = tile_noise(32, 2)
    base = np.array([0.93, 0.88, 0.76])
    color = base * (0.86 + 0.1 * n1 + 0.05 * n2)[..., None]
    chips = tile_noise(5) > 0.78
    color[chips] = color[chips] * 0.82 + np.array([0.62, 0.55, 0.47]) * 0.18
    save("fortaleza_yeso", color, n2 * 0.4 + chips * 0.3, 2.0)


def main():
    muro(); suelo(); madera(); tejado(); yeso()
