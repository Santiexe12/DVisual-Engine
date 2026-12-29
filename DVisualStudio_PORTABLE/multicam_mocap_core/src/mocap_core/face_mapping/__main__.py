import argparse,json
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description="D’Visual Face Map")
    p.add_argument("--character",type=Path)
    p.add_argument("--inspect",type=Path,help="Validate a saved session without displaying raw observations")
    p.add_argument("--fit",type=Path,help="Fit saved views and report metrics without changing Character")
    args=p.parse_args()
    if args.inspect or args.fit:
        from .project import load
        s=load(args.inspect or args.fit)
        if args.fit:
            if not args.character:p.error("--character required")
            from .fit import fit_character
            from character_core.api import CharacterCore
            fit_character(s,CharacterCore(),args.character)
        print(json.dumps(dict(profile=s.meta["profile"],slots=len(s.views),
            coverage={k:s.coverage(k) for k in s.views},nme=(s.fit or {}).get("nme"))))
        return
    from .ui import Window,W
    app=W.QApplication.instance() or W.QApplication([])
    w=Window(args.character)
    w.show()
    app.exec()

if __name__=="__main__":main()
