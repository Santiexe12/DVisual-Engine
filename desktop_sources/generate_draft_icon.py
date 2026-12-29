"""Rebuild the original D’Visual icon from the owner's Alpha 0.21 logo.
The legacy script name is retained for build-tool compatibility.
No new artwork is generated; the historical brand image is the source.
"""
from pathlib import Path
import shutil
from PIL import Image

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
    logo.save(base / "DVisual.ico", sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
    for size in (64,128):
        logo.resize((size,size), Image.Resampling.LANCZOS).save(base / f"DVisual_Logo_{size}.png")
    shutil.copy2(base / "DVisual.ico", brand / "DVisual.ico")
    shutil.copy2(base / "DVisual_Logo_128.png", brand / "DVisual_Logo_128.png")

if __name__ == "__main__":
    main()
