"""FO1 focused acceptance matrix. Only synthetic temporary fixtures, no external apps."""
from __future__ import annotations
import contextlib,csv,hashlib,json,os,platform,sqlite3,subprocess,sys,tempfile,threading,time,tracemalloc,unittest
from pathlib import Path
from unittest.mock import patch
from folder_optimizer.service import FolderOptimizer,csv_cell
from folder_optimizer.models import FOError,Plan,Cancelled,as_data
from folder_optimizer.classifier import normalize_extensions,parse_rules
from folder_optimizer.safety import safe_rel,Parent
from folder_optimizer import executor

def put(root,rel,data=b"fixture"):
    p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);return p
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class Crash(BaseException):pass
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="FO1 {prueba} á ");self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name);self.src=self.base/"Origen ñ";self.src.mkdir();self.dest=self.base/"Destino é";self.dest.mkdir();self.state=self.base/"Estado";self.s=FolderOptimizer(self.state)
    def snap(self):return self.s.scan(self.src)
    def ids(self,s,*paths):return [next(r.record_id for r in s.records if r.relative_path==p) for p in paths]
    def plan(self,s,paths,action="quarantine",**policy):
        if action in ("copy","move"):policy.setdefault("destination",str(self.dest))
        return self.s.build_plan(s,self.ids(s,*paths),action,policy)
    def token(self,p,**kw):return self.s.confirm(p.id,p.digest,affirmative=True,**kw)
    def runp(self,p,**kw):return self.s.execute(p.id,self.token(p),**kw)
    def target(self,p,i=0):return Path(p.destination)/p.items[i].destination
    def test_P01_filters_cli_and_rules(self):
        names=["a.TMP","b.bak","archivo.tar.gz","archive.gz","x.tar.gz.bak",".gitignore","README","árbol.BlEnD1","dot.txt","tmp.txt"]
        for n in names:put(self.src,n)
        put(self.src,"stone_albedo.png",b"png");put(self.src,"stone_roughness.png",b"rough");put(self.src,"move.fbx",b"unknown")
        snap=self.snap();self.assertTrue(snap.complete)
        found={r.relative_path for r in self.s.select(snap,{"extensions":".tmp, BAK\n.tar.gz"})}
        self.assertEqual(found,{"a.TMP","b.bak","archivo.tar.gz","x.tar.gz.bak"})
        self.assertEqual([r.relative_path for r in self.s.select(snap,{"extensions":"<dotfile>"})],[".gitignore"])
        self.assertEqual([r.relative_path for r in self.s.select(snap,{"extensions":"<sin-extension>"})],["README"])
        self.assertEqual([r.relative_path for r in self.s.select(snap,{"extensions":"blend1"})],["árbol.BlEnD1"])
        for val in ("*","../tmp","x/y","x:*"):
            with self.assertRaises(FOError):normalize_extensions(val)
        self.assertEqual(next(r.category for r in snap.records if r.relative_path=="move.fbx"),"ambiguo 3D/animación")
        a=self.s.analyze(snap,{"duplicates":False});self.assertTrue(any({x["map"] for x in g["members"]}=={"color","rugosidad"} for g in a.pbr_candidates))
        # Actual launcher entrypoint / CLI, tiny fixture and explicit confirmation.
        p=subprocess.run([sys.executable,"-m","folder_optimizer","--help"],capture_output=True,text=True);self.assertEqual(p.returncode,0);self.assertIn("execute",p.stdout)
        def cli(*args,code=0):
            p=subprocess.run([sys.executable,"-m","folder_optimizer","--state-dir",str(self.state),"--quiet",*args],capture_output=True,text=True)
            self.assertEqual(p.returncode,code,(p.stdout,p.stderr));return json.loads(p.stdout)
        counts=cli("extensions",snap.id);self.assertEqual(counts[".tmp"],1)
        listed=cli("list",snap.id,"--extensions","tmp");self.assertEqual(listed["total"],1)
        cli("plan",snap.id,"quarantine","--extensions","",code=3);cli("plan",snap.id,"quarantine","--category","",code=3)
        plan=cli("plan",snap.id,"quarantine","--extensions","tmp")["plan"]
        self.assertTrue((self.src/"a.TMP").exists())
        cli("execute",plan["id"],code=3)
        rr=cli("execute",plan["id"],"--yes","--digest",plan["digest"]);self.assertEqual(rr["applied"],1)
        restore=cli("restore",rr["run_id"],"--item",plan["items"][0]["id"])["plan"]
        cli("execute",restore["id"],"--yes","--digest",restore["digest"]);self.assertEqual((self.src/"a.TMP").read_bytes(),b"fixture")
    def test_P02_preview_cancel_altered(self):
        f=put(self.src,"preview.tmp",b"data");h=sha(f);snap=self.snap()
        p=self.plan(snap,["preview.tmp"]);self.assertEqual(sha(f),h);self.assertFalse(self.target(p).exists())
        self.assertRaises(FOError,self.s.confirm,p.id,"a"*64,affirmative=True)
        token=self.token(p);d=p.data();d["items"][0]["source"]="otra.tmp"
        with self.assertRaises(FOError):Plan.parse(d)
        # Mutation in DB after confirmation cannot execute.
        with self.s.journal.connect() as db:db.execute("UPDATE plans SET data=? WHERE id=?",(json.dumps(d),p.id))
        with self.assertRaises(FOError):self.s.execute(p.id,token)
        self.assertEqual(sha(f),h)
        p=self.plan(snap,["preview.tmp"]);t=self.token(p);event=threading.Event();event.set()
        r=self.s.execute(p.id,t,event);self.assertEqual(r.applied,0);self.assertEqual(sha(f),h)
        with self.assertRaises(FOError):self.s.execute(p.id,t)
        # Cancel while actual copying staged data, not before process.
        f2=put(self.src,"cancel.tmp",b"a"*(3*1024*1024));h2=sha(f2);p=self.plan(self.snap(),["cancel.tmp"],"copy")
        event.clear()
        def hook(name,run,item):
            if name=="after_stage":event.set()
        self.s.executor.hook=hook;r=self.runp(p,cancel=event)
        self.assertEqual(r.applied,0);self.assertEqual(sha(f2),h2);self.assertFalse(self.target(p).exists());self.assertFalse(list(self.dest.rglob(".fo-stage-*")))
    def test_P03_duplicates_hardlink_keeper(self):
        a=put(self.src,"keep/a.tmp",b"same123");b=put(self.src,"dup/b.tmp",b"same123");c=put(self.src,"different.tmp",b"xxxxxxx")
        link=put(self.src,"hard.orig",b"hard123")
        try:os.link(link,self.src/"hard-copy.tmp");hard=True
        except (OSError,NotImplementedError):hard=False
        snap=self.snap();analysis=self.s.analyze(snap,{"prefer_folders":["keep"]});self.assertEqual(len(analysis.duplicates),1)
        group=analysis.duplicates[0];self.assertEqual(group["keeper_path"],"keep/a.tmp");self.assertEqual(set(group["paths"]),{"keep/a.tmp","dup/b.tmp"})
        p=self.s.build_plan(snap,group["members"],"quarantine",{"analysis_id":analysis.id,"duplicate_only":True})
        self.assertFalse(self.s.validate_plan(p).valid)
        p=self.s.build_plan(snap,[group["members"][1]],"quarantine",{"analysis_id":analysis.id,"duplicate_only":True})
        # Change keeper after plan while leaving selected byte-for-byte unchanged.
        t=self.token(p);a.write_bytes(b"new1234");r=self.s.execute(p.id,t);self.assertEqual(r.applied,0);self.assertEqual(b.read_bytes(),b"same123")
        a.write_bytes(b"same123");snap=self.snap();analysis=self.s.analyze(snap,{"prefer_folders":["keep"]});g=analysis.duplicates[0]
        p=self.s.build_plan(snap,[g["members"][1]],"quarantine",{"analysis_id":analysis.id,"duplicate_only":True});r=self.runp(p)
        self.assertEqual(r.applied,1);self.assertTrue(a.exists());self.assertFalse(b.exists());self.assertEqual(self.target(p).read_bytes(),a.read_bytes());self.assertEqual(c.read_bytes(),b"xxxxxxx")
        if hard:
            p=self.plan(snap,["hard-copy.tmp"]);self.assertFalse(self.s.validate_plan(p).valid);self.assertEqual(link.read_bytes(),b"hard123")
        else:print("P03 hardlink no disponible en SO; rama no ejecutada",flush=True)
    def test_P04_collision_and_reserved(self):
        f=put(self.src,"same.TMP",b"source");put(self.dest,"SAME.tmp",b"dest")
        s=self.snap();p=self.plan(s,["same.TMP"],"move")
        self.assertFalse(self.s.validate_plan(p).valid);self.assertEqual((self.dest/"SAME.tmp").read_bytes(),b"dest")
        p=self.plan(s,["same.TMP"],"move",collision="rename");self.assertIn(" (1)",p.items[0].destination)
        r=self.runp(p);self.assertEqual(r.applied,1);self.assertEqual(self.target(p).read_bytes(),b"source");self.assertEqual((self.dest/"SAME.tmp").read_bytes(),b"dest");self.assertFalse(f.exists())
        for n in ("CON","NUL.tmp","COM1.txt","LPT2","a/../b","C:/file","a:ads","a\\b"):
            with self.assertRaises(FOError):safe_rel(n)
        f=put(self.src,"new.tmp",b"new");p=self.plan(self.snap(),["new.tmp"],"copy");t=self.token(p)
        self.target(p).write_bytes(b"occupied");r=self.s.execute(p.id,t);self.assertEqual(r.applied,0);self.assertEqual(self.target(p).read_bytes(),b"occupied");self.assertEqual(f.read_bytes(),b"new")
    def test_P05_traversal_ancestor_and_protected(self):
        f=put(self.src,"nested/move.tmp",b"inside");outside=self.base/"Fuera";outside.mkdir();victim=put(outside,"move.tmp",b"outside")
        put(self.src,".git/config",b"protected");put(self.src,"api-key.txt",b"opaque")
        for n in ("../Fuera/move.tmp","/tmp/a","a//b","a/./b"):
            with self.assertRaises(FOError):safe_rel(n)
        symlink=(self.src/"link.tmp")
        try:symlink.symlink_to(victim);available=True
        except (OSError,NotImplementedError):available=False
        s=self.snap();self.assertFalse(any(r.relative_path==".git/config" for r in s.records));
        with self.assertRaises(FOError):self.s.scan(self.src/".git")
        badstate=self.src/".git"/"state-invalid"
        with self.assertRaises(FOError):FolderOptimizer(badstate)
        self.assertFalse(badstate.exists());self.assertFalse(self.s.validate_plan(self.plan(s,["api-key.txt"])).valid)
        if available:
            self.assertNotEqual(next(r.kind for r in s.records if r.relative_path=="link.tmp"),"file")
            p=self.plan(s,["link.tmp"]);self.assertFalse(self.s.validate_plan(p).valid)
            p=self.plan(s,["nested/move.tmp"]);t=self.token(p);(self.src/"nested").rename(self.src/"held");(self.src/"nested").symlink_to(outside,target_is_directory=True)
            r=self.s.execute(p.id,t);self.assertEqual(r.applied,0);self.assertEqual(victim.read_bytes(),b"outside");self.assertEqual((self.src/"held/move.tmp").read_bytes(),b"inside")
            # Destination ancestor swapped after confirmation.
            g=put(self.src,"folder/file.tmp",b"g");(self.dest/"folder").mkdir()
            p=self.plan(self.snap(),["folder/file.tmp"],"move");t=self.token(p);(self.dest/"folder").rmdir();(self.dest/"folder").symlink_to(outside,target_is_directory=True)
            r=self.s.execute(p.id,t);self.assertEqual(r.applied,0);self.assertTrue(g.exists());self.assertFalse((outside/"file.tmp").exists())
        else:print("P05 symlinks no disponibles en plataforma; caso de reemplazo no ejecutado",flush=True)
    def test_P06_stale_missing_locked(self):
        changed=put(self.src,"changed.tmp",b"one");missing=put(self.src,"missing.tmp",b"two");locked=put(self.src,"locked.tmp",b"three")
        s=self.snap();p=self.plan(s,["changed.tmp","missing.tmp","locked.tmp"]);t=self.token(p)
        changed.write_bytes(b"modified");missing.unlink()
        original=Parent.open
        def guarded(self,*args,**kw):
            if self.name=="locked.tmp":raise PermissionError("sharing violation simulado")
            return original(self,*args,**kw)
        with patch.object(Parent,"open",guarded):r=self.s.execute(p.id,t)
        self.assertEqual(r.applied,0);self.assertEqual(changed.read_bytes(),b"modified");self.assertFalse(missing.exists());self.assertEqual(locked.read_bytes(),b"three")
        self.assertEqual(r.skipped+r.failed,3);self.assertFalse(any(self.target(p,i).exists() for i in range(3)))
    def test_P07_restore_collision_and_purge(self):
        f=put(self.src,"folder/data.tmp",b"known bytes");h=sha(f)
        p=self.plan(self.snap(),["folder/data.tmp"],clean_empty=True);r=self.runp(p)
        self.assertEqual(r.applied,1);self.assertFalse(f.exists());self.assertFalse(f.parent.exists());self.assertEqual(sha(self.target(p)),h)
        f=put(self.src,"folder/data.tmp",b"later change")
        restore=self.s.restore_plan(r.run_id,[p.items[0].id]);self.assertFalse(self.s.validate_plan(restore).valid)
        restore=self.s.restore_plan(r.run_id,[p.items[0].id],"rename");rr=self.runp(restore)
        self.assertEqual(rr.applied,1);self.assertEqual(f.read_bytes(),b"later change");self.assertEqual(sha(self.target(restore)),h)
        self.assertFalse(self.target(p).exists());self.assertEqual(self.s.operations(r.run_id)[0]["state"],"RESTORED")
        # Irreversible purge is separate with additional explicit phrase.
        x=put(self.src,"purge.tmp",b"purge");p=self.plan(self.snap(),["purge.tmp"]);r=self.runp(p)
        pp=self.s.purge_plan(r.run_id,[p.items[0].id])
        with self.assertRaises(FOError):self.token(pp)
        t=self.token(pp,permanent_confirmation=self.s.confirmation_phrase(pp));rr=self.s.execute(pp.id,t)
        self.assertEqual(rr.applied,1);self.assertFalse(self.target(p).exists());self.assertEqual(self.s.operations(r.run_id)[0]["state"],"PURGED")
        y=put(self.src,"delete.tmp",b"delete");dp=self.plan(self.snap(),["delete.tmp"],"delete")
        with self.assertRaises(FOError):self.token(dp)
        self.assertTrue(y.exists());t=self.token(dp,permanent_confirmation=self.s.confirmation_phrase(dp));self.assertEqual(self.s.execute(dp.id,t).applied,1);self.assertFalse(y.exists())
    def test_P08_cross_volume_simulation(self):
        # Force cross-volume branch without external mounts. Unique fault per item.
        if os.name=="nt":
            f=put(self.src,"windows_metadata.tmp",b"metadata");p=self.plan(self.snap(),[f.name],"move")
            with patch.object(executor,"same_device",return_value=False):r=self.runp(p)
            self.assertEqual(r.applied,0);self.assertEqual(f.read_bytes(),b"metadata");self.assertFalse(self.target(p).exists())
            print("Windows: movimiento entre volúmenes bloqueado por política de metadatos; prueba de copia no destructiva.")
            p=self.plan(self.snap(),[f.name],"copy")
            with patch.object(executor,"same_device",return_value=False):r=self.runp(p)
            self.assertEqual(r.applied,1);self.assertEqual(sha(self.target(p)),sha(f));return
        for fault in ("space","copy","hash","unlink","success"):
            file=put(self.src,fault+".tmp",b"data:"+fault.encode()*50000);h=sha(file);p=self.plan(self.snap(),[file.name],"move")
            def hook(name,run,item):
                if fault=="copy" and name=="after_stage":raise OSError("copia fallida simulada")
                if fault=="hash" and name=="before_verify":
                    _,d=self.s.journal.operation(run,item);target=self.target(p).parent/d["temp"]
                    with target.open("r+b") as f:f.seek(0);f.write(b"bad")
                if fault=="unlink" and name=="before_unlink":raise OSError("unlink fallido simulado")
            self.s.executor.hook=hook
            with patch.object(executor,"same_device",return_value=False),contextlib.ExitStack() as stack:
                if fault=="space":stack.enter_context(patch.object(executor,"free_space",side_effect=FOError("SPACE","Espacio insuficiente simulado")))
                r=self.runp(p)
            if fault=="success":
                self.assertEqual(r.applied,1,r);self.assertFalse(file.exists());self.assertEqual(sha(self.target(p)),h)
            else:
                self.assertTrue(file.exists(),fault);self.assertEqual(sha(file),h)
                if fault=="unlink":
                    self.assertEqual(r.recovery_required,1);self.assertEqual(sha(self.target(p)),h)
                    rec=self.s.recover_pending();self.assertEqual(rec.pending[0]["choices"],["keep_both","finish_move"])
                    self.s.reconcile(r.run_id,p.items[0].id,"keep_both",f"keep_both:{r.run_id}:{p.items[0].id}")
                    self.assertEqual(sha(file),h);self.assertEqual(sha(self.target(p)),h)
                else:self.assertFalse(self.target(p).exists(),fault);self.assertFalse(list(self.dest.rglob(".fo-stage-*")))
    def test_P09_interruption_recovery(self):
        for phase in ("after_intent","after_publish","after_unlink"):
            f=put(self.src,phase+".tmp",phase.encode());h=sha(f);p=self.plan(self.snap(),[f.name]);t=self.token(p)
            def hook(name,run,item):
                if name==phase:raise Crash("interrupción simulada")
            self.s.executor.hook=hook
            with self.assertRaises(Crash):self.s.execute(p.id,t)
            # New service startup automatically reconciles; no source deletion if both exist.
            self.s=FolderOptimizer(self.state)
            if phase=="after_intent":
                self.assertTrue(f.exists());self.assertEqual(sha(f),h);self.assertEqual(self.s.operations(p.id)[0]["state"],"SKIPPED")
            elif phase=="after_publish":
                self.assertTrue(f.exists());self.assertEqual(sha(self.target(p)),h);self.assertEqual(len(self.s.recovery.pending),1)
                rr=self.s.reconcile(p.id,p.items[0].id,"finish_move",f"finish_move:{p.id}:{p.items[0].id}")
                self.assertEqual(rr.applied,1);self.assertFalse(f.exists());self.assertEqual(sha(self.target(p)),h)
            else:
                self.assertFalse(f.exists());self.assertEqual(sha(self.target(p)),h);self.assertEqual(self.s.operations(p.id)[0]["state"],"COMMITTED")
        # Corrupted quarantine cannot restore, even unchanged mtime/size.
        f=put(self.src,"corrupt.tmp",b"aaaa");p=self.plan(self.snap(),["corrupt.tmp"]);r=self.runp(p)
        q=self.target(p);st=q.stat();q.write_bytes(b"bbbb");os.utime(q,ns=(st.st_atime_ns,st.st_mtime_ns))
        rp=self.s.restore_plan(r.run_id,[p.items[0].id]);rr=self.runp(rp)
        self.assertEqual(rr.applied,0);self.assertFalse(f.exists());self.assertEqual(q.read_bytes(),b"bbbb")
    def test_P10_godot_graph(self):
        put(self.src,"project.godot",b'[application]\nrun/main_scene="res://main.tscn"')
        put(self.src,"main.tscn",b'[gd_scene load_steps=2 uid="uid://scene"]\n[ext_resource type="Texture2D" uid="uid://tex" path="res://assets/rock.png" id="1"]\n')
        rock=put(self.src,"assets/rock.png",b"texture");put(self.src,"assets/rock.png.import",b'[remap]\nuid="uid://tex"\npath="res://.godot/imported/rock.ctex"')
        put(self.src,"hero.gd",b'extends Node\nvar rock=preload("res://assets/rock.png")\nfunc test(n):\n  return load("res://assets/"+n)\n')
        put(self.src,"hero.gd.uid",b"uid://hero");put(self.src,"opaque.scn",b"\x00binary")
        put(self.src,"assets/unused.png",b"maybe");put(self.src,"assets/rock área.png",b"space");put(self.src,"space.tres",'[gd_resource type="Resource"]\n[ext_resource type="Texture2D" path="res://assets/rock área.png" id="1"]'.encode("utf-8"));put(self.src,".godot/shader_cache/cache.dat",b"cache")
        s=self.snap();a=self.s.analyze(s,{"duplicates":False});g=a.godot
        self.assertTrue(any(e["target"]=="assets/rock área.png" and e["resolved"] for e in g["edges"]));self.assertEqual(g["uid_index"]["uid://tex"],"assets/rock.png");self.assertEqual(g["uid_index"]["uid://hero"],"hero.gd")
        self.assertTrue(any(e["target"]=="assets/rock.png" and e["kind"]=="uid" and e["resolved"] for e in g["edges"]))
        self.assertIn("assets/rock.png.import",g["sidecars"]["assets/rock.png"]);self.assertEqual(g["classifications"]["assets/rock.png"],"referenciado")
        self.assertEqual(g["classifications"]["assets/unused.png"],"indeterminado");self.assertIn(".godot/shader_cache/cache.dat",g["cache_candidates"])
        self.assertTrue(any("Binario" in e["reason"] for e in g["risks"]));self.assertTrue(any("Carga no literal" in e["reason"] or "concatenada" in e["reason"] for e in g["risks"]))
        for f in ("assets/rock.png","assets/unused.png","hero.gd","assets/rock.png.import"):
            p=self.plan(s,[f],analysis_id=a.id);self.assertFalse(self.s.validate_plan(p).valid)
        p=self.plan(s,["assets/rock.png"],"copy",analysis_id=a.id);r=self.runp(p);self.assertEqual(r.applied,1);self.assertEqual(sha(rock),sha(self.target(p)))
    def test_P12_csv_presets_schema(self):
        for x in ("=1","+2","-3","@a","\tfoo","\rfoo","  =evil"):self.assertTrue(csv_cell(x).startswith("'"))
        out=self.base/"report.csv";self.s.export_report([{"value":"=1+2"},{"value":"normal"}],out,"csv")
        with out.open(newline="",encoding="utf-8") as f:self.assertEqual(list(csv.DictReader(f))[0]["value"],"'=1+2")
        with self.assertRaises(FOError):self.s.export_report([{"value":"overwrite"}],out,"csv")
        rules={"schema_version":1,"rules":[{"id":"r2","priority":1,"enabled":True,"predicates":{"extensions":["tmp"]},"destination":"Temporal","exclusions":[]},{"id":"r1","priority":1,"enabled":True,"predicates":{"extensions":["tmp"]},"destination":"Primero","exclusions":[]}]}
        self.assertEqual(parse_rules(rules)[0].id,"r1")
        put(self.src,"rule.tmp",b"rule");p=self.plan(self.snap(),["rule.tmp"],"move",rules=rules)
        self.assertEqual(p.items[0].destination,"Primero/rule.tmp")
        for bad in ({"schema_version":2,"rules":[]},{"schema_version":1,"rules":[{"id":"x","priority":1,"enabled":True,"predicates":{"eval":"os.remove()"},"destination":"x","exclusions":[]}]}):
            with self.assertRaises(FOError):parse_rules(bad)
        d=p.data();d["schema_version"]=99
        with self.assertRaises(FOError):Plan.parse(d)
    def test_P15_scale(self):
        for i in range(10000):put(self.src,f"{i//1000:02d}/file_{i:05d}.tmp",b"x")
        tracemalloc.start();start=time.perf_counter();s=self.snap();elapsed=time.perf_counter()-start;_,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
        self.assertEqual(s.total["files"],10000);self.assertEqual(s.total["logical_bytes"],10000);self.assertTrue(s.complete)
        self.assertEqual(len(self.s.page(s.id,500,200,".tmp")),200)
        metrics=dict(files=10000,logical_bytes=10000,cold_scan_s=round(elapsed,4),python_peak_tracemalloc_bytes=peak,platform=platform.platform(),python=sys.version.split()[0],note="Escaneo frío incluye SQLite y overhead tracemalloc; pico Python no RSS")
        print("BENCHMARK "+json.dumps(metrics),flush=True)
        path=os.environ.get("FO1_METRICS")
        if path:Path(path).write_text(json.dumps(metrics,indent=2),encoding="utf-8")
if __name__=="__main__":unittest.main(verbosity=2)
