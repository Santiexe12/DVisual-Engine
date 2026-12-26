"""Original provisional development icon. No imported art/fonts; not a grant of trademark rights."""
from pathlib import Path
from PIL import Image,ImageDraw
import shutil

def main():
    root=Path(__file__).resolve().parents[1]
    base=root/"DVisualStudio_PORTABLE/desktop"
    brand=root/"desktop_sources/branding"
    base.mkdir(exist_ok=True);brand.mkdir(exist_ok=True)
    ico=Image.new("RGBA",(512,512)); d=ImageDraw.Draw(ico)
    d.rounded_rectangle((24,24,488,488),radius=102,fill="#18243b",outline="#6687bd",width=12)
    # An angular D and V monogram, drawn as geometric lines rather than a font.
    d.line([(120,122),(120,388),(220,388),(290,324),(290,188),(220,122),(120,122)],fill="#d2e4ff",width=32,joint="curve")
    d.line([(260,268),(334,388),(417,238)],fill="#6ab9e9",width=32,joint="curve")
    ico.save(base/"DVisual.ico",sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
    for size in (64,128):ico.resize((size,size),Image.Resampling.LANCZOS).save(base/f"DVisual_Logo_{size}.png")
    shutil.copy2(base/"DVisual.ico",brand/"DVisual.ico")
    shutil.copy2(base/"DVisual_Logo_128.png",brand/"DVisual_Logo_128.png")
if __name__=="__main__":main()
