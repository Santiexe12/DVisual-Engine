"""D'Visual display internationalization (GPL-3.0-or-later).

No project fields, commands, paths, hashes or exported identifiers are translated.
A single small catalogue is loaded lazily. Spanish remains the compatibility default.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations
import json
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path

LANGUAGES = ("es", "en")
CATALOG = Path(__file__).with_name("catalog.json")
_language = None
_catalogs = None
_patterns = None

def preference_path():
    if os.name == "nt" or os.environ.get("LOCALAPPDATA"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home()/".local/share")
    return base/"DVisualDesktop"/"language.txt"

def normalize(value):
    return value if value in LANGUAGES else "es"

def language():
    global _language
    if _language is None:
        env = os.environ.get("DV_LANGUAGE")
        if env in LANGUAGES:
            _language = env
        else:
            try:
                with preference_path().open("r", encoding="ascii") as stream:
                    value = stream.read(16).strip()
            except (OSError, UnicodeError):
                value = ""
            _language = normalize(value)
    return _language

def set_language(value, persist=True):
    """Atomically persist only the two-letter preference; failed writes leave state unchanged."""
    global _language
    if value not in LANGUAGES:
        raise ValueError("Unsupported language")
    if persist:
        path = preference_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=".language-")
        try:
            with os.fdopen(fd,"w",encoding="ascii",newline="\n") as stream:
                stream.write(value+"\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name,path)
        finally:
            if os.path.exists(name):os.unlink(name)
    _language=value
    os.environ["DV_LANGUAGE"]=value
    _translate.cache_clear()
    return value

def _load():
    global _catalogs, _patterns
    if _catalogs is None:
        try:
            data=json.loads(CATALOG.read_text(encoding="utf-8"))
            _catalogs={k:dict(data[k]) for k in LANGUAGES}
            # Explicit anchored templates; captured runtime values stay untouched.
            _patterns={k:[(re.compile(x[0]),x[1]) for x in data["templates"][k]] for k in LANGUAGES}
        except (OSError,ValueError,KeyError,TypeError,re.error):
            _catalogs={"es":{},"en":{}}
            _patterns={"es":[],"en":[]}

@lru_cache(maxsize=1024)
def _translate(text,lang,structured=False):
    _load()
    table=_catalogs[lang]
    if text in table:return table[text]
    stripped=text.strip()
    if stripped and stripped!=text and stripped in table:
        left=len(text)-len(text.lstrip());right=len(text)-len(text.rstrip())
        return text[:left]+table[stripped]+(text[-right:] if right else "")
    if structured:
        # The caller identifies a message field. Never run arbitrary word replacement.
        for pattern, template in _patterns[lang]:
            m=pattern.fullmatch(text)
            if m:
                return template.format(*m.groups())
        if "\n" in text:
            return "\n".join(_translate(line,lang,True) for line in text.split("\n"))
    return text

def tr(value,lang=None):
    """Translate a presentation label, retaining unknown values and technical identifiers."""
    if not isinstance(value,str) or not value:return value
    if len(value)>4096:return value
    return _translate(value,normalize(lang) if lang is not None else language())

def message(value,lang=None):
    """Translate known messages/templates; preserve unknown diagnostic details verbatim."""
    if not isinstance(value,str):value=str(value)
    if len(value)>4096:
        return "\n".join(message(line,lang) if len(line)<=4096 else line for line in value.split("\n"))
    return _translate(value,normalize(lang) if lang is not None else language(),True)

def localized_search(value):
    return " ".join(dict.fromkeys([str(value),str(tr(value,"es")),str(tr(value,"en"))]))

def install_ui():
    """Process-local adapter. Qt bridge localizes natively; classic Tk uses this adapter."""
    from .tk_adapter import install
    install()
