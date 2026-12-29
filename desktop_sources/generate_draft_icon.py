"""Rebuild the original D’Visual icon from the owner's Alpha 0.21 logo.
The legacy script name is retained for build-tool compatibility.
No new artwork is generated; the historical brand image is the source.
"""
from pathlib import Path
import shutil
import io
import struct
from PIL import Image

def write_windows_ico(logo, destination):
    """Use 32-bit bottom-up DIBs and explicit planes=1 for shell-sized images.
    A 256 px PNG is supported by Windows Vista and newer. Older small-image
    extractors expect a DIB with XOR pixels and a DWORD-aligned AND mask.
    """
    sizes = (16, 24, 32, 48, 64, 128, 256)
    directory = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    payload = bytearray()
    for size in sizes:
        im = logo.resize((size, size), Image.Resampling.LANCZOS)
        if size == 256:
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            data = buf.getvalue()
        else:
            xor = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes("raw", "BGRA")
            alpha = im.getchannel("A")
            stride = ((size + 31) // 32) * 4
            mask = bytearray(stride * size)
            pixels = alpha.load()
            for y in range(size):
                for x in range(size):
                    if pixels[x, size - 1 - y] == 0:
                        mask[y * stride + x // 8] |= 0x80 >> (x % 8)
            header = struct.pack("<IiiHHIIiiII", 40, size, size*2, 1, 32, 0,
                                 len(xor)+len(mask), 0, 0, 0, 0)
            data = header + xor + mask
        dim = size % 256
        directory.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32,
                                     len(data), 6+16*len(sizes)+len(payload)))
        payload.extend(data)
    destination.write_bytes(directory+payload)

def main():
    root = Path(__file__).resolve().parents[1]
    base = root / "DVisualStudio_PORTABLE/desktop"
    brand = root / "desktop_sources/branding"
    source = brand / "DVisual_Logo_Original.webp"
    with Image.open(source) as original:
        logo = original.convert("RGBA")
    if logo.size != (1024, 1024):
        raise ValueError("Expected the original square D’Visual logo")
    # High-DPI source, native Windows icon sizes and lossless PNGs for Qt/Linux.
    write_windows_ico(logo, base / "DVisual.ico")
    for size in (64,128):
        logo.resize((size,size), Image.Resampling.LANCZOS).save(base / f"DVisual_Logo_{size}.png")
    shutil.copy2(base / "DVisual.ico", brand / "DVisual.ico")
    shutil.copy2(base / "DVisual_Logo_128.png", brand / "DVisual_Logo_128.png")

if __name__ == "__main__":
    main()
