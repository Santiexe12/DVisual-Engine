from pathlib import Path
import shutil,tempfile,hashlib
OLD={'tester_preview_rooms.gd': '5bec0c62583ece453ea42a5bb7f06dc2448bd1587d8c508272798fe230cdef13', 'hud_observer.gd': 'e1f4ccc93dd85f2a8b6ff719fea4f633c27452fd6c12c7dcfa25b39da87eea4f', 'traje_data.gd': 'e3b80b46a0251ce55f05d3d3dcda0d37dbded4379d852eff0fbce4c9c88f7b9a', 'round_presentation.gd': 'c73a552ebbf654bc040c7edbde24f59e60761273a1f15c8e4514dcd49ad6bf44', 'hud_typography.gd': '628b7cba7a1727da6fab449485fce192a86c9a9e0983a5c43bf1459253bbc582'}
from hud_install import write

def install(project,kind):
    project=project.resolve()
    if not (project/'project.godot').is_file():raise ValueError('Falta project.godot')
    names=['project.godot']+['scripts/'+name+'.gd' for name in ('hud_observer','hud_keys','roulette_frame','hud_skin','ui_distribution','hud_typography','touch_controls','ui_style','tester_level','survival','waves','tester_preview_rooms','round_presentation')]
    bundle=Path(__file__).resolve().parent/'scripts'
    if kind=='install_test_rooms' and not (project/'scripts/ruleta.gd').is_file():
        raise ValueError('Mundo Test necesita scripts/ruleta.gd de Zombodia. No se modificó el proyecto.')
    managed={'hud_observer','hud_typography','hud_keys','hud_skin','ui_distribution','roulette_frame'} if kind!='round_editor' else set()
    if kind=='install_test_rooms':managed.add('tester_preview_rooms')
    if kind in ('install_test_rooms','round_editor'):managed.add('round_presentation')
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        original={}
        for name in names:
            path=project/name
            if path.resolve()!=path:raise ValueError('Ruta enlazada '+name)
            original[name]=path.read_bytes() if path.is_file() else None
            if original[name] is None:continue
            content=original[name]
            if path.stem in managed:
                packaged=(bundle/path.name).read_bytes()
                if hashlib.sha256(content).hexdigest()==OLD.get(path.name):
                    content=packaged
                elif content.replace(b'\r\n',b'\n')!=packaged.replace(b'\r\n',b'\n') and path.stem not in ('hud_skin','ui_distribution'):
                    raise ValueError(f'{name} está personalizado. Se conservó sin aplicar cambios. Revisa la versión antes de vincular.')
            write(work/name,content)
        if kind=='install_test_rooms':
            from install_test_rooms import install_rooms
            install_rooms(work)
        elif kind=='round_editor':
            from round_assets import link_scripts
            link_scripts(work)
        elif kind=='hud_install':
            from hud_install import install as link
            link(work)
        else:raise ValueError(kind)
        plan={n:(work/n).read_bytes() for n in names if (work/n).is_file() and (work/n).read_bytes()!=original[n]}
        if not plan:return 'La integración ya estaba aplicada.'
        backup=Path(tempfile.mkdtemp(prefix='.edie-respaldo-',dir=project))
        (backup/'.gdignore').touch()
        for name in plan:
            if original[name] is not None:write(backup/name,original[name])
        (backup/'nuevos.txt').write_text('\n'.join(n for n in plan if original[n] is None),encoding='utf8')
        done=[]
        try:
            for name in sorted(plan,key=lambda n:n=='project.godot'):
                path=project/name
                if (path.read_bytes() if path.exists() else None)!=original[name]:raise ValueError('El archivo cambió durante la instalación. '+name)
                write(path,plan[name])
                done.append(name)
        except Exception:
            for n in reversed(done):
                if original[n] is None:(project/n).unlink(missing_ok=True)
                else:write(project/n,original[n])
            raise
        return f'{len(done)} archivos vinculados. Respaldo en {backup}'
