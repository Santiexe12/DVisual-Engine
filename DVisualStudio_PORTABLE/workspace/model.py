"""Persistent workspace contract. UI-specific state only, never touches project files."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import json,os,tempfile
from .custom import defaults,clean,Assets,STUDIOS

DEFAULT_THEME="deep_ocean"
THEMES={
    "deep_ocean":{"bg":"#0c121d","sidebar":"#101b29","panel":"#172435","panel_hover":"#203247","border":"#2c3d52","text":"#edf4ff","muted":"#a7bad0","accent":"#85b5ff","button":"#396ebd","button_hover":"#4b83d4","active":"#213a57","green":"#75d4ac","danger":"#ec9c9c"},
    "graphite":{"bg":"#131518","sidebar":"#1b1e23","panel":"#22262c","panel_hover":"#2b3038","border":"#3b424d","text":"#f2f4f7","muted":"#aab3bf","accent":"#a5b8d0","button":"#3c5372","button_hover":"#4c6587","active":"#354254","green":"#8ad6a4","danger":"#ec9c9c"},
    "nebula":{"bg":"#1b152c","sidebar":"#211a35","panel":"#302642","panel_hover":"#3c3052","border":"#4a3d61","text":"#f5efff","muted":"#c0b0db","accent":"#b69bff","button":"#624593","button_hover":"#7857ad","active":"#473366","green":"#8dd9b7","danger":"#ffadbb"},
    "light_studio":{"bg":"#e7edf5","sidebar":"#f5f8fc","panel":"#ffffff","panel_hover":"#dce7f5","border":"#bdcce0","text":"#182b43","muted":"#4f627e","accent":"#235caa","button":"#c6dcf9","button_hover":"#b2cdf2","active":"#d4e4f9","green":"#176846","danger":"#a42c39"},
}
THEMES["liquid"]=dict(THEMES["deep_ocean"],bg="#091326",sidebar="#0e1c34",panel="#162c47",
                       accent="#7ce6ff",button="#295c88",active="#244666",border="#395471")
PROFILES=("Ligero","Equilibrado","Ultra")
STYLE=("accent","font","font_scale","wallpaper","wallpaper_mode","wallpaper_dim",
       "panel_opacity","animate_background","columns")

def style(raw):
    layout=clean(raw)
    return {k:layout[k] for k in STYLE}

def fluid(raw):
    raw=raw if isinstance(raw,dict) else {}
    return dict(profile=raw.get("profile") if raw.get("profile") in PROFILES else PROFILES[0],
                motion=raw.get("motion") is not False, compact=raw.get("compact") is True,
                collapsed=raw.get("collapsed") is True, large_icons=raw.get("large_icons") is True)

def default():
    return {"styles":{},"fluid":fluid({}),"favorites":[],"schema":2,"theme":DEFAULT_THEME,"layout":defaults(),"recent_launches":[],"projects":[]}
class Store:
    def __init__(self,path):
        self.path=Path(path)
        self.warning=""
        self.assets=Assets(self.path.parent/"workspace_assets")
        self.state=self.load()
    def load(self):
        d=default()
        if not self.path.exists():return d
        try:
            raw=json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw,dict) or raw.get("schema") not in (1,2):raise ValueError("Formato desconocido")
            theme=raw.get("theme")
            if theme in THEMES:d["theme"]=theme
            d["layout"]=clean(raw.get("layout"))
            d["fluid"]=fluid(raw.get("fluid"))
            styles=raw.get("styles")
            if isinstance(styles,dict):
                d["styles"]={k:style(styles[k]) for k in THEMES if isinstance(styles.get(k),dict)}
            fav=raw.get("favorites")
            if isinstance(fav,list):d["favorites"]=[k for k in STUDIOS if k in fav[:50]]
            rec=raw.get("recent_launches",[])
            if isinstance(rec,list):
                d["recent_launches"]=[{"studio":x["studio"],"time":x["time"]} for x in rec[:50] if isinstance(x,dict) and x.get("studio") in STUDIOS and isinstance(x.get("time"),str)][:12]
            projects=raw.get("projects",[])
            if isinstance(projects,list):
                seen=set()
                for item in projects[:200]:
                    if not isinstance(item,dict) or not isinstance(item.get("path"),str) or not item["path"]:continue
                    path=item["path"]
                    if not Path(path).is_absolute() or path in seen:continue
                    seen.add(path);d["projects"].append({"path":path,"name":Path(path).name or path})
            return d
        except (OSError,ValueError,TypeError) as e:
            self.warning="No se pudo leer la configuración; se conservará el archivo original."
            return d
    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        if self.warning and self.path.exists():
            # Preserve a corrupt or unknown-version configuration before replacing it.
            import shutil
            backup=self.path.with_name(self.path.name+".backup-"+datetime.now().strftime("%Y%m%d%H%M%S%f"))
            shutil.copyfile(self.path,backup)
        fd,tmp=tempfile.mkstemp(dir=self.path.parent,prefix=".workspace-",suffix=".json")
        try:
            with os.fdopen(fd,"w",encoding="utf-8") as f:
                json.dump(self.state,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path);self.warning=""
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    def add_project(self,path):
        p=Path(path).resolve()
        if not p.is_dir():raise ValueError("Selecciona una carpeta existente.")
        key=str(p)
        if any(os.path.normcase(x["path"])==os.path.normcase(key) for x in self.state["projects"]):return False
        if len(self.state["projects"])>=200:raise ValueError("Límite de 200 carpetas fijadas.")
        self.state["projects"].insert(0,{"path":key,"name":p.name or key});self.save();return True
    def remove_project(self,path):
        self.state["projects"]=[x for x in self.state["projects"] if x["path"]!=path];self.save()
    def record_launch(self,studio):
        if studio not in STUDIOS:raise ValueError("Estudio desconocido")
        rec=[x for x in self.state["recent_launches"] if x["studio"]!=studio]
        self.state["recent_launches"]=[{"studio":studio,"time":datetime.now(timezone.utc).isoformat()}]+rec[:11];self.save()
    def set_theme(self,theme):
        if theme not in THEMES:raise ValueError("Tema desconocido")
        # Legacy palette-only caller keeps the current layout on first use.
        self.set_appearance(theme,self.for_theme(theme) if theme in self.state["styles"] else self.state["layout"])

    def for_theme(self,theme):
        layout=self.state["layout"].copy()
        if theme!=self.state["theme"]:
            layout.update(self.state["styles"].get(theme,style({})))
        return clean(layout)

    def set_appearance(self,theme,layout,options=None):
        if theme not in THEMES:raise ValueError("Tema desconocido")
        old=self.state.copy()
        self.state["styles"]={**old["styles"],old["theme"]:style(old["layout"]),theme:style(layout)}
        if options is not None:self.state["fluid"]=fluid(options)
        self.state["theme"]=theme;self.state["layout"]=clean(layout)
        try:self.save()
        except OSError:self.state=old;raise
