"""Public FO1 API shared by CLI and future FO2. No widgets."""
from __future__ import annotations
from pathlib import Path
import csv,os,json
from .models import *
from .journal import Journal
from .scanner import scan as scan_impl
from .classifier import pbr_groups,matches,normalize_extensions,parse_rules
from .duplicates import find_duplicates
from .references import graph
from .planner import build,validate,restoration
from .executor import Executor,result_report
from .recovery import recover,resolve
from .safety import overlaps,absolute,checked_dir
class FolderOptimizer:
    def __init__(self,state_dir=None,*,_fault_hook=None,auto_recover=True):
        self.journal=Journal(state_dir);self.executor=Executor(self.journal,_fault_hook)
        self.recovery=self.recover_pending() if auto_recover else RecoveryReport(SCHEMA,0,[],[])
    def scan(self,root,options=None,cancel=None,emit=None):
        root=checked_dir(root);require(not overlaps(root,self.journal.root),"STATE","state_dir debe estar fuera de la raíz analizada")
        return scan_impl(root,options,cancel,emit,self.journal.root,self.journal.save_snapshot)
    def analyze(self,snapshot,options=None,cancel=None,emit=None):
        s=self.journal.snapshot(snapshot if isinstance(snapshot,str) else snapshot.id)
        opts=dict(options or {});require(set(opts)<={"duplicates","prefer_folders"} and type(opts.get("duplicates",True))is bool,"OPTIONS","Opciones de análisis inválidas")
        prog=Progress(emit);dups=[];errors=[];warnings=list(s.warnings);refs={};complete=s.complete
        try:
            if opts.get("duplicates",True):dups,errors=find_duplicates(s,opts,cancel,prog)
            refs=graph(s,cancel,prog)
        except Cancelled:complete=False;warnings.append("Análisis cancelado")
        a=Analysis(SCHEMA,s.id,uid(),dups,pbr_groups(s.records),refs,warnings,errors,complete and not errors);self.journal.save_analysis(a);prog.send("analyze",len(s.records),len(s.records),message="Análisis terminado",terminal=True);return a
    def select(self,snapshot,filters=None,*,offset=0,limit=None):
        s=self.journal.snapshot(snapshot if isinstance(snapshot,str) else snapshot.id)
        f=dict(filters or {})
        require(set(f)<={"extensions","category","min_bytes","max_bytes","since_ns","before_ns","folder","name"},"FILTER","Filtro desconocido")
        if "extensions" in f:f["extensions"]=normalize_extensions(f["extensions"]);require(f["extensions"],"FILTER","Filtro de extensiones vacío")
        for k in ("min_bytes","max_bytes","since_ns","before_ns"):
            if k in f:require(type(f[k]) is int and f[k]>=0,"FILTER","Rango inválido")
        require(f.get("min_bytes",0)<=f.get("max_bytes",2**63),"FILTER","Rango invertido")
        for k in ("category","folder","name"):
            if k in f:require(isinstance(f[k],str) and f[k].strip(),"FILTER","Texto inválido o vacío")
        result=[r for r in s.records if matches(r,f)]
        return result[offset:] if limit is None else result[offset:offset+limit]
    def page(self,snapshot_id,offset=0,limit=200,extension=None):return self.journal.page(snapshot_id,offset,limit,extension)
    def build_plan(self,snapshot,selection,action,policy=None):
        s=self.journal.snapshot(snapshot if isinstance(snapshot,str) else snapshot.id)
        opts=dict(policy or {});a=None
        if opts.get("analysis_id"):
            a=self.journal.analysis(opts["analysis_id"]);require(a.snapshot_id==s.id,"ANALYSIS","Análisis de otro snapshot")
        else:
            # No expensive hashing when planning: only conservative reference metadata.
            a=Analysis(SCHEMA,s.id,uid(),[],pbr_groups(s.records),graph(s,None,Progress()),[],[],s.complete)
        return build(s,selection,action,opts,self.journal,a)
    def validate_plan(self,plan):
        p=self.journal.plan(plan if isinstance(plan,str) else plan.id)
        if not isinstance(plan,str):require(plan.check().data()==p.data(),"PLAN_DIGEST","Plan no coincide con diario")
        return validate(p,self.journal)
    def confirmation_phrase(self,plan):
        p=self.journal.plan(plan if isinstance(plan,str) else plan.id)
        return f"BORRAR {len(p.items)} ARCHIVOS {sum(i.bytes for i in p.items)} BYTES"
    def confirm(self,plan_id,plan_digest,*,affirmative=False,permanent_confirmation=None):
        require(affirmative is True,"CONFIRM","Confirmación afirmativa requerida")
        p=self.journal.plan(plan_id);require(p.digest==plan_digest,"PLAN_DIGEST","Digest no coincide")
        report=self.validate_plan(p);require(report.valid,"BLOCKED","No hay items ejecutables; revisa bloqueos")
        irreversible=any(i.action in ("delete","purge") for i in p.items)
        if irreversible:require(permanent_confirmation==self.confirmation_phrase(p),"CONFIRM","Falta confirmación irreversible exacta")
        return self.journal.confirm(p.id,p.digest,irreversible)
    def execute(self,plan_id,confirmation_token,cancel=None,emit=None):
        require(isinstance(confirmation_token,str) and confirmation_token,"CONFIRM","Token requerido")
        p=self.journal.plan(plan_id)
        return self.executor.execute(p,confirmation_token,cancel,emit)
    def restore_plan(self,run_id,item_ids,conflict_policy="skip"):return restoration(self.journal,run_id,item_ids,conflict_policy)
    def purge_plan(self,run_id,item_ids):return restoration(self.journal,run_id,item_ids,"skip",purge=True)
    def restore(self,run_id,item_ids,conflict_policy="skip",cancel=None,emit=None):
        # Calling this method with explicit item IDs is the caller's confirmation; CLI previews first.
        p=self.restore_plan(run_id,item_ids,conflict_policy);token=self.confirm(p.id,p.digest,affirmative=True);return self.execute(p.id,token,cancel,emit)
    def recover_pending(self):return recover(self.journal)
    def reconcile(self,run_id,item_id,choice,confirmation,cancel=None):return resolve(self.journal,run_id,item_id,choice,confirmation,cancel)
    def history(self):return self.journal.history()
    def run_report(self,run_id):
        pid,_,_=self.journal.run_info(run_id);return result_report(self.journal,run_id,pid)
    def operations(self,run_id):
        return [dict(run_id=r,item_id=i,state=s,**d) for r,i,s,d in self.journal.operations(run_id)]
    def export_report(self,report,path,format="json"):
        # Explicitly requested output; refuse overwrite and protected/reparse ancestors.
        from .safety import writable_root,stat_root,Parent,protected,identity
        from .executor import inode_same
        p=absolute(path);root=writable_root(p.parent);require(not overlaps(p,self.journal.root),"PATH","Informe fuera de datos internos")
        require(not protected(p.name),"PATH","Nombre de informe protegido")
        require(format in ("json","csv"),"REPORT","Formato no soportado")
        data=as_data(report)
        with Parent(root,p.name,stat_root(root)) as dest:
            dest.reserve_check();tmp=".fo-report-"+uid();fd=dest.open(tmp,flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL);ident=identity(os.fstat(fd))
            try:
                with os.fdopen(fd,"w",encoding="utf-8",newline="") as f:
                    if format=="json":json.dump(data,f,ensure_ascii=False,indent=2);f.write("\n")
                    elif format=="csv":
                        rows=data if isinstance(data,list) else data.get("errors",[]) if isinstance(data,dict) else []
                        require(isinstance(rows,list),"REPORT","CSV requiere filas")
                        fields=sorted({k for row in rows for k in row})
                        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
                        for row in rows:writer.writerow({k:csv_cell(row.get(k,"")) for k in fields})
                    else:raise FOError("REPORT","Formato no soportado")
                    f.flush();os.fsync(f.fileno())
                dest.publish(dest,tmp);dest.fsync()
            finally:
                if dest.exists(tmp) and inode_same(dest.lstat(tmp),ident):dest.unlink(tmp)
    @property
    def project(self):
        """FO2 project transactional adapter shares the journal and writer lock."""
        from .project import ProjectService
        if not hasattr(self,"_project"):self._project=ProjectService(self.journal)
        return self._project


def csv_cell(v):
    s=canonical(v) if isinstance(v,(dict,list)) else str(v)
    if s.startswith(("=","+","-","@","\t","\r")) or s.lstrip().startswith(("=","+","-","@")):s="'"+s
    return s
