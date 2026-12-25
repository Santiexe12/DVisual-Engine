from __future__ import annotations
import os,time,stat,fnmatch
from pathlib import Path
from collections import Counter
from .models import *
from .safety import checked_dir,dir_identity,kind,protected,overlaps,absolute,INSTALL,mount_paths,is_mount,protected_root
from .classifier import extension,classify
def scan(root,options,cancel,emit,state_dir,persist=None):
    root=checked_dir(root);state_dir=Path(state_dir)
    opts=dict(options or {})
    require(set(opts)<={"allow_mounts","exclusions","category_overrides"} and type(opts.get("allow_mounts",False))is bool and isinstance(opts.get("exclusions",[]),list) and all(isinstance(x,str) for x in opts.get("exclusions",[])),"OPTIONS","Opciones de scan inválidas")
    require(not root.is_relative_to(state_dir),"ROOT","No se escanean datos del optimizer")
    require(not root.is_relative_to(INSTALL),"ROOT","No se escanea la instalación")
    require(not protected_root(root),"ROOT","Raíz dentro de directorio protegido")
    from .classifier import normalize_extensions
    mapping=opts.get("category_overrides",{});require(isinstance(mapping,dict),"OPTIONS","Mapa de categorías inválido")
    custom={}
    for ext,cat in mapping.items():
        norm=normalize_extensions([ext]);require(len(norm)==1 and norm[0].count(".")==1 and norm[0].startswith(".") and isinstance(cat,str) and cat.strip() and len(cat)<=80 and not any(ord(c)<32 for c in cat),"OPTIONS","Categoría inválida")
        custom[norm[0]]=cat
    rid=dir_identity(root.lstat());root_id=uuid.uuid5(uuid.NAMESPACE_URL,str(root)+":"+str(rid)).hex;sid=uid();start=now();records=[];errors=[];warnings=[]
    if root==Path(root.anchor) or root==Path.home() or Path.home().is_relative_to(root):warnings.append("Raíz amplia: solo análisis; escritura bloqueada.")
    total=Counter();ext_counts=Counter();ext_bytes=Counter();categories=Counter();logical=0;hard=set();unique=0;prog=Progress(emit);stack=[(root,"",rid)];cancelled=False;mounts=mount_paths()
    try:
        while stack:
            p,prefix,expected=stack.pop();cancel_check(cancel)
            # lstat again; directory may have changed. POSIX scandir from nofollow fd.
            try:
                st=p.lstat()
                if kind(st)!="directory" or dir_identity(st)!=expected:raise FOError("PATH","Directorio cambió")
                fd=None
                try:
                    if os.name=="posix" and hasattr(os,"O_NOFOLLOW"):
                        fd=os.open(root.anchor,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                        for part in p.parts[1:]:
                            n=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);os.close(fd);fd=n
                        require(dir_identity(os.fstat(fd))==expected and dir_identity(root.lstat())==rid,"PATH","Directorio o raíz cambió")
                    with os.scandir(fd if fd is not None else p) as entries:
                        for ent in entries:
                            cancel_check(cancel);rel=(prefix+"/"+ent.name) if prefix else ent.name;full=p/ent.name
                            if full==state_dir or full==INSTALL or any(fnmatch.fnmatchcase(rel,x) for x in opts.get("exclusions",[])):continue
                            try:s=ent.stat(follow_symlinks=False)
                            except OSError as e:errors.append(dict(path=rel,code=type(e).__name__,message=str(e.errno)));continue
                            typ=kind(s);flags=[];prot=protected(rel)
                            if prot:flags.append("protected")
                            if s.st_dev!=rid["device"] or str(full) in mounts or (typ=="directory" and is_mount(full,mounts)):flags.append("mount")
                            # Only inventory the well-known shader cache under .godot, not editor state or other caches.
                            rel_parts=Path(rel).parts
                            godot_inventory=(".godot" in rel_parts and (rel_parts[-1]==".godot" or rel_parts[rel_parts.index(".godot")+1:rel_parts.index(".godot")+2]==("shader_cache",)))
                            if typ=="directory" and (not prot or godot_inventory) and ("mount" not in flags or opts.get("allow_mounts",False)):
                                stack.append((full,rel,dir_identity(s)));continue
                            if typ!="file":flags.append("nonregular")
                            if s.st_nlink>1 and typ=="file":flags.append("hardlink")
                            if not s.st_ino:flags.append("identity_unavailable")
                            if any(0xD800<=ord(c)<=0xDFFF for c in rel):errors.append(dict(path=rel.encode("utf-8","backslashreplace").decode(),code="ENCODING",message="Nombre no representable en JSON UTF-8"));continue
                            ext=extension(ent.name) if typ=="file" else ""
                            if typ=="file":
                                logical+=s.st_size;key=(s.st_dev,s.st_ino)
                                if s.st_nlink<=1 or key not in hard:
                                    unique+=s.st_size
                                    if s.st_nlink>1:hard.add(key)
                                ext_counts[ext]+=1;ext_bytes[ext]+=s.st_size;categories[custom.get(ext,classify(ent.name))]+=1
                            rec=FileRecord(uid(),root_id,rel,s.st_size,s.st_mtime_ns,s.st_dev,s.st_ino,typ,ext,custom.get(ext,classify(ent.name)) if typ=="file" else "otros",
                              dict(mode=s.st_mode,nlink=s.st_nlink,uid=getattr(s,"st_uid",None),gid=getattr(s,"st_gid",None),allocated=getattr(s,"st_blocks",0)*512 if hasattr(s,"st_blocks") else None,attributes=getattr(s,"st_file_attributes",0)),flags,
                              f"{s.st_dev}:{s.st_ino}" if typ=="file" and s.st_nlink>1 else None,"metadata" if typ=="file" else "not_applicable")
                            records.append(rec);total[typ]+=1;prog.send("scan",len(records),None,logical)
                finally:
                    if fd is not None:os.close(fd)
            except (OSError,FOError) as e:
                if isinstance(e,Cancelled):raise
                errors.append(dict(path=prefix,code=getattr(e,"code",type(e).__name__),message=str(e)))
    except Cancelled:cancelled=True;warnings.append("Escaneo cancelado; snapshot incompleto.")
    # Stable presentation and incremental storage after scan; list contains metadata only.
    records.sort(key=lambda r:(r.relative_path.casefold(),r.relative_path))
    result=Snapshot(SCHEMA,sid,root_id,str(root),rid["device"],rid,start,now(),opts,
       dict(records=len(records),files=total["file"],logical_bytes=logical,unique_logical_bytes=unique,physical_bytes=None,extensions=dict(ext_counts),extension_bytes=dict(ext_bytes),categories=dict(categories),kinds=dict(total)),
       errors,not errors and not cancelled,records,warnings)
    if persist:persist(result)
    prog.send("scan",len(records),len(records),logical,"Cancelado" if cancelled else "Escaneo terminado",terminal=True)
    return result
