import json,re
from eventos import DIRECTOS, SFX, catalog

def q(s): return json.dumps(s,ensure_ascii=False)

def plan(root):
    events,titles=catalog(root)
    changes={}; sources={}; skipped=[]
    def read(name):
        path=root/'scripts'/(name+'.gd')
        if path not in sources:
            sources[path]=path.read_text(encoding='utf-8-sig') if path.exists() else None
        return path,sources[path]
    def replace(name,old,new,label):
        path,s=read(name)
        if s is not None and new in s:return
        if s is None or s.count(old)!=1:
            skipped.append(label);return
        sources[path]=s.replace(old,new,1)
    for key,(_,script,original,args) in DIRECTOS.items():
        old=f'Sfx.play("{original}", {args})'
        new=f'Sfx.play("combate/{key}" if Sfx.get_stream("combate/{key}") != null else "{original}", {args})'
        replace(script,old,new,key)
    # Sustituye el sonido de multibaja y evita duplicar la voz de doble baja.
    replace('meta','if _multi == 2:', 'if _multi == 2 and Sfx.get_stream("combate/multi_2") == null:', 'voz doble baja')
    replace('meta','Sfx.play("multi_%d" % mini(index, 4), -2.0, 0.0)', 'Sfx.play("combate/multi_%d" % index if Sfx.get_stream("combate/multi_%d" % index) != null else "multi_%d" % mini(index, 4), -2.0, 0.0)', 'multibajas')
    # Voz original si el usuario no personaliza el anuncio.
    for key,call in [('instant_kill','say("instant-kill",3)'),('final_warning','say("final-warning",4)')]:
        path,s=read('siege_events'); marker=f'# ZD AUDIO V2 {key}'
        if s is not None and marker in s:continue
        m=re.search(r'(?m)^([\t ]*)'+re.escape(call)+r'\s*$',s or '')
        if not m: skipped.append(key);continue
        ind=m.group(1)
        block=f'{ind}{marker}\n{ind}if Sfx.get_stream("combate/{key}") != null:\n{ind}\tSfx.play("combate/{key}", -2.0, 0.0)\n{ind}else:\n{ind}\t{call}'
        sources[path]=s[:m.start()]+block+s[m.end():]
    # Hook en el punto común de anuncios: no carga archivos al mostrar el cartel.
    path,s=read('survival')
    marker='# ZD AUDIO V2 ANNOUNCE'
    if s is not None and marker not in s:
        m=re.search(r'(?m)^func announce\([^\n]*\) -> void:\s*$',s)
        if m:
            # Después de validaciones, justo antes de mostrar el texto.
            start=m.end(); end=s.find('\nfunc ',start); end=len(s) if end<0 else end
            section=s[start:end]; anchor=re.search(r'(?m)^\t_banner_title\.(?:text\s*=|show\()',section)
            if anchor:
                pos=start+anchor.start(); sources[path]=s[:pos]+'\t'+marker+'\n\tSfx.zd_announcement(title, subtitle)\n'+s[pos:]
            else: skipped.append('anuncios generales')
        else: skipped.append('anuncios generales')
    elif s is None: skipped.append('anuncios generales')
    # Sfx: precarga al arrancar, preserva límites de canales y sonidos originales.
    path,s=read('sfx')
    if s is None: raise ValueError('No existe scripts/sfx.gd; no se modificó el proyecto.')
    tail=''
    if '# ZD AUDIO V2 CORE' not in s:
        m=re.search(r'(?m)^func _ready\(\) -> void:\s*$',s)
        if not m: raise ValueError('No se reconoce Sfx._ready; no se modificó el proyecto.')
        pos=m.end(); s=s[:pos]+'\n\tzd_warm_audio()'+s[pos:]
        anchor='func get_stream(sound: String) -> AudioStream:'
        if s.count(anchor)!=1:raise ValueError('No se reconoce Sfx.get_stream; no se modificó el proyecto.')
        s=s.replace(anchor,anchor+'\n\tif ZD_BASIC.has(sound):\n\t\tvar custom: AudioStream = _cache.get("combate/" + String(ZD_BASIC[sound]))\n\t\tif custom != null:\n\t\t\treturn custom',1)
    else:
        # Only replace the known generated block. User code after it stays intact.
        if s.count('# ZD AUDIO V2 CORE')!=1:raise ValueError('Bloque de audio duplicado en sfx.gd')
        prefix,block=s.split('# ZD AUDIO V2 CORE',1)
        end='\n\t\tplay(sound, -4.0, 0.0)'
        if block.count(end)!=1 or 'func zd_announcement(' not in block:
            raise ValueError('Bloque de audio distinto del esperado. Se conserva sfx.gd.')
        body,tail=block.split(end,1)
        if re.findall(r'(?m)^func (\w+)',body)!=['zd_warm_audio','zd_announcement']:
            raise ValueError('El bloque de audio contiene funciones personalizadas.')
        s=prefix.rstrip()+'\n'
        tail=tail.removeprefix('\n')
    code='\n# ZD AUDIO V2 CORE\n'
    code+='const ZD_KEYS = '+json.dumps(list(events),ensure_ascii=False)+'\n'
    code+='const ZD_TITLES = '+json.dumps(titles,ensure_ascii=False)+'\n'
    code+='const ZD_BASIC = '+json.dumps({k:'efecto_'+k for k in SFX})+'\n'
    code+='''
func zd_warm_audio() -> void:
	for key in ZD_KEYS:
		get_stream("combate/" + String(key))

func zd_announcement(title: String, subtitle: String) -> void:
	# Estos eventos ya tienen un disparador individual.
	if title in ["CACERÍA", "SOBRECARGA", "MUERTE INSTANTÁNEA"]:
		return
	if title == "SEGUNDO ALIENTO" and subtitle.is_empty():
		return
	var key: String = String(ZD_TITLES.get(title, "otros"))
	if title.begins_with("RONDA "):
		key = "ronda_superada" if title.ends_with("SUPERADA") else "ronda"
		if key == "ronda":
			var number_text := title.trim_prefix("RONDA ").strip_edges()
			if number_text.is_valid_int():
				var round_sound := "ronda_%02d" % number_text.to_int()
				if _cache.get("combate/" + round_sound) != null:
					key = round_sound
	elif title.begins_with("¡JEFE DEL SECTOR"):
		key = "jefe_sector"
	elif title.begins_with("SECTOR ") and title.ends_with("COMPLETADO"):
		key = "sector_completado"
	elif title.begins_with("ARENA ") and title != "ARENA DESPEJADA":
		key = "arena_inicio"
	elif subtitle == "CAÍDO DEL CIELO":
		key = "arma_elemental"
	var sound := "combate/" + key
	if _cache.get(sound) != null:
		play(sound, -4.0, 0.0)
'''
    if tail or '# ZD AUDIO V2 CORE' in path.read_text(encoding='utf-8-sig'):
        expected=code.split('func zd_warm_audio()',1)[-1].rstrip()
        current=(body+end).split('func zd_warm_audio()',1)[-1].rstrip()
        if current!=expected:
            raise ValueError('Se detectaron cambios manuales en la lógica de audio. No se reemplazó sfx.gd.')
    sources[path]=s.rstrip()+'\n'+code+tail
    for path,data in sources.items():
        if data is None:continue
        before=path.read_bytes()
        newline='\r\n' if b'\r\n' in before else '\n'
        after=data.replace('\n',newline).encode('utf-8-sig' if before.startswith(b'\xef\xbb\xbf') else 'utf-8')
        if before.decode('utf-8-sig').replace('\r\n','\n')!=data: changes[path]=(before,after)
    return changes,skipped
