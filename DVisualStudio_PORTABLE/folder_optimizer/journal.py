"""SQLite journal; each call opens its own short-lived connection. FULL sync."""
from __future__ import annotations
import os,sqlite3,json,contextlib
from pathlib import Path
from .models import *
from .safety import checked_dir,kind,absolute,writable_root,INSTALL,overlaps,guard_root_path
DEFAULT=lambda:Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData"/"Local"))/"DVisualStudio"/"folder_optimizer" if os.name=="nt" else Path(os.environ.get("XDG_DATA_HOME",Path.home()/".local"/"share"))/"DVisualStudio"/"folder_optimizer"
DDL="""
CREATE TABLE IF NOT EXISTS roots(id TEXT PRIMARY KEY, path TEXT NOT NULL, volume INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY, root_id TEXT NOT NULL REFERENCES roots(id), meta TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS records(snapshot_id TEXT NOT NULL REFERENCES snapshots(id), id TEXT NOT NULL, ext TEXT, relative_path TEXT, data TEXT NOT NULL, PRIMARY KEY(snapshot_id,id));
CREATE INDEX IF NOT EXISTS records_ext ON records(snapshot_id,ext);
CREATE INDEX IF NOT EXISTS records_path ON records(snapshot_id,relative_path);
CREATE INDEX IF NOT EXISTS snapshot_root ON snapshots(root_id);
CREATE TABLE IF NOT EXISTS analyses(id TEXT PRIMARY KEY, snapshot_id TEXT NOT NULL REFERENCES snapshots(id), data TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS analyses_snapshot ON analyses(snapshot_id);
CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY, snapshot_id TEXT REFERENCES snapshots(id), data TEXT NOT NULL, confirmation TEXT, irreversible TEXT, executed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, plan_id TEXT NOT NULL REFERENCES plans(id), started_ns INTEGER, ended_ns INTEGER, state TEXT, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS operations(run_id TEXT NOT NULL REFERENCES runs(id),item_id TEXT NOT NULL,state TEXT NOT NULL,data TEXT NOT NULL, PRIMARY KEY(run_id,item_id));
CREATE INDEX IF NOT EXISTS op_state ON operations(state);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs(id),item_id TEXT,state TEXT,timestamp INTEGER,detail TEXT);
"""
class Journal:
    def __init__(self,state_dir=None):
        raw=absolute(state_dir or DEFAULT());require(not overlaps(raw,INSTALL),"STATE","Datos fuera de la instalación")
        require(raw!=Path(raw.anchor) and raw!=Path.home(),"STATE","state_dir no puede ser raíz amplia")
        guard_root_path(raw,allow_state=True);self.root=checked_dir(raw,create=True);writable_root(self.root,allow_state=True)
        self.db=self.root/"journal.sqlite3"
        self.quarantine=checked_dir(self.root/"quarantine",create=True)
        for p in (self.db,self.root/"journal.sqlite3-wal",self.root/"journal.sqlite3-shm",self.root/"journal.sqlite3-journal"):
            if p.exists() or p.is_symlink():require(kind(p.lstat())=="file" and p.lstat().st_nlink==1,"STATE","Archivo interno no seguro")
        with self.connect() as db:
            v=db.execute("PRAGMA user_version").fetchone()[0]
            require(v in (0,SCHEMA),"SCHEMA","Versión SQLite desconocida")
            if v==0:
                require(not db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(),"SCHEMA","BD existente sin versión")
                db.executescript(DDL);db.execute("PRAGMA user_version=1")
    @contextlib.contextmanager
    def connect(self):
        if self.db.exists():require(kind(self.db.lstat())=="file" and self.db.lstat().st_nlink==1,"STATE","Diario no es archivo propio")
        db=sqlite3.connect(self.db,timeout=8)
        try:
            db.execute("PRAGMA foreign_keys=ON");db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA busy_timeout=8000")
            # DELETE journal mode is portable; durable FULL, short transactions.
            with db:yield db
        finally:db.close()
    @contextlib.contextmanager
    def writer(self):
        # One cooperative writer for this managed data directory and all of its roots/quarantine.
        lock=self.root/"writer.lock"
        fd=os.open(lock,os.O_CREAT|os.O_RDWR|getattr(os,"O_NOFOLLOW",0),0o600)
        try:
            require(kind(os.fstat(fd))=="file" and os.fstat(fd).st_nlink==1 and kind(lock.lstat())=="file","STATE","Lock no seguro")
            if os.fstat(fd).st_size==0:os.write(fd,b"0")
            os.lseek(fd,0,0)
            try:
                if os.name=="nt":
                    import msvcrt;msvcrt.locking(fd,msvcrt.LK_NBLCK,1)
                else:
                    import fcntl;fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as e:raise FOError("BUSY","Otro escritor usa Folder Optimizer") from e
            yield
        finally:os.close(fd)
    def save_snapshot(self,s):
        meta={f.name:getattr(s,f.name) for f in __import__("dataclasses").fields(s) if f.name!="records"}
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO roots VALUES(?,?,?)",(s.root_id,s.root,s.volume))
            db.execute("INSERT INTO snapshots VALUES(?,?,?)",(s.id,s.root_id,canonical({**meta,"complete":False})))
        for i in range(0,len(s.records),512):
            with self.connect() as db:
                db.executemany("INSERT INTO records VALUES(?,?,?,?,?)",((s.id,r.record_id,r.extension,r.relative_path,canonical(as_data(r))) for r in s.records[i:i+512]))
        with self.connect() as db:db.execute("UPDATE snapshots SET meta=? WHERE id=?",(canonical(meta),s.id))
    def snapshot(self,id,records=True):
        with self.connect() as db:
            row=db.execute("SELECT meta FROM snapshots WHERE id=?",(id,)).fetchone()
            require(row,"NOT_FOUND","Snapshot desconocido")
            data=json.loads(row[0]);data["records"]=[strict(FileRecord,json.loads(x[0])) for x in db.execute("SELECT data FROM records WHERE snapshot_id=? ORDER BY relative_path COLLATE NOCASE, relative_path",(id,))] if records else []
        return strict(Snapshot,data)
    def page(self,id,offset=0,limit=200,ext=None):
        require(type(offset)is int and offset>=0 and type(limit)is int and 1<=limit<=500,"PAGE","Paginación inválida")
        with self.connect() as db:
            sql="SELECT data FROM records WHERE snapshot_id=?";args=[id]
            if ext is not None:sql+=" AND ext=?";args.append(ext)
            sql+=" ORDER BY relative_path COLLATE NOCASE, relative_path LIMIT ? OFFSET ?";args.extend((limit,offset))
            return [strict(FileRecord,json.loads(r[0])) for r in db.execute(sql,args)]
    def save_analysis(self,a):
        with self.connect() as db:db.execute("INSERT INTO analyses VALUES(?,?,?)",(a.id,a.snapshot_id,canonical(as_data(a))))
    def analysis(self,id):
        with self.connect() as db:r=db.execute("SELECT data FROM analyses WHERE id=?",(id,)).fetchone()
        require(r,"NOT_FOUND","Análisis desconocido");return strict(Analysis,json.loads(r[0]))
    def save_plan(self,p):
        with self.connect() as db:db.execute("INSERT INTO plans(id,snapshot_id,data) VALUES(?,?,?)",(p.id,p.snapshot_id,canonical(p.data())))
    def plan(self,id):
        with self.connect() as db:r=db.execute("SELECT data FROM plans WHERE id=?",(id,)).fetchone()
        require(r,"NOT_FOUND","Plan desconocido");return Plan.parse(json.loads(r[0]))
    def confirm(self,id,dig,irreversible=False):
        token=uid()
        with self.connect() as db:
            row=db.execute("SELECT data,executed FROM plans WHERE id=?",(id,)).fetchone()
            require(row and not row[1],"PLAN","Plan inexistente o ya ejecutado")
            p=Plan.parse(json.loads(row[0]));require(p.digest==dig,"PLAN_DIGEST","Digest no coincide")
            db.execute("UPDATE plans SET confirmation=?,irreversible=? WHERE id=?",(token,uid() if irreversible else None,id))
            return token
    def begin(self,p,token,run_id=None):
        run_id=run_id or uid()
        with self.connect() as db:
            r=db.execute("SELECT data,confirmation,irreversible,executed FROM plans WHERE id=?",(p.id,)).fetchone()
            require(r and not r[3] and r[1] and token==r[1] and Plan.parse(json.loads(r[0])).data()==p.data(),"CONFIRM","Confirmación ausente, plan cambiado o ya ejecutado")
            if any(i.action in ("delete","purge") for i in p.items):require(r[2],"CONFIRM","Falta segunda confirmación irreversible")
            db.execute("UPDATE plans SET executed=1,confirmation=NULL,irreversible=NULL WHERE id=?",(p.id,))
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?)",(run_id,p.id,now(),None,"RUNNING",canonical(dict(root=p.root,destination=p.destination))))
            for i in p.items:
                data=dict(item=as_data(i),source_root=p.root,source_root_id=p.root_identity,dest_root=p.destination,dest_root_id=p.destination_identity,method=None,sha256=None,temp=None,temp_identity=None,dest_identity=None,error="",created_dirs=[],parent_run=i.preconditions.get("parent_run"),parent_item=i.preconditions.get("parent_item"))
                db.execute("INSERT INTO operations VALUES(?,?,?,?)",(run_id,i.id,State.PLANNED.value,canonical(data)))
        return run_id
    def operation(self,run,item):
        with self.connect() as db:r=db.execute("SELECT state,data FROM operations WHERE run_id=? AND item_id=?",(run,item)).fetchone()
        require(r,"NOT_FOUND","Operación desconocida");return r[0],json.loads(r[1])
    def update(self,run,item,state,**patch):
        # Commit journal intent before returning to filesystem code.
        with self.connect() as db:
            row=db.execute("SELECT state,data FROM operations WHERE run_id=? AND item_id=?",(run,item)).fetchone()
            require(row,"JOURNAL","Operación desconocida")
            d=json.loads(row[1]);d.update(patch)
            db.execute("UPDATE operations SET state=?,data=? WHERE run_id=? AND item_id=?",(state,canonical(d),run,item))
            db.execute("INSERT INTO events(run_id,item_id,state,timestamp,detail) VALUES(?,?,?,?,?)",(run,item,state,now(),patch.get("error","")))
        return d
    def operations(self,run=None,pending=False):
        with self.connect() as db:
            sql="SELECT run_id,item_id,state,data FROM operations WHERE 1";args=[]
            if run:sql+=" AND run_id=?";args.append(run)
            if pending:sql+=" AND state NOT IN ('COMMITTED','SKIPPED','FAILED','RESTORED','PURGED')"
            return [(a,b,c,json.loads(d)) for a,b,c,d in db.execute(sql,args)]
    def finish(self,run,state):
        with self.connect() as db:db.execute("UPDATE runs SET ended_ns=?,state=? WHERE id=?",(now(),state,run))
    def run_info(self,run):
        with self.connect() as db:r=db.execute("SELECT plan_id,state,data FROM runs WHERE id=?",(run,)).fetchone()
        require(r,"NOT_FOUND","Ejecución desconocida");return r[0],r[1],json.loads(r[2])
    def history(self):
        with self.connect() as db:return [dict(run_id=x[0],plan_id=x[1],started_ns=x[2],ended_ns=x[3],state=x[4]) for x in db.execute("SELECT id,plan_id,started_ns,ended_ns,state FROM runs ORDER BY started_ns DESC")]
