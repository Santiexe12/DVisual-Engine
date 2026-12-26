import re, unicodedata
from pathlib import Path
# Los ocho identificadores anteriores se conservan, incluidos sus archivos WAV.
DIRECTOS = {
    'caceria': ('CACERÍA · enemigo marcado','combat_hunt','combo_up','-9.0'),
    'nucleo': ('CACERÍA · cae el núcleo','combat_hunt','pillar_crack','-7.0'),
    'sobrecarga': ('SOBRECARGA · recoges el núcleo','combat_hunt','match_start','-8.0'),
    'critico': ('REMATE CRÍTICO','critical_finish','combo_up','-14.0, 0.03'),
    'aliento': ('SEGUNDO ALIENTO · revives','survival','combo_up','-2.0, 0.0'),
    'combo': ('Sube el combo','survival','combo_up','-4.0, 0.0'),
    'combo_roto': ('Combo interrumpido','survival','combo_break','-6.0, 0.0'),
    'combo_expira': ('Se agota el combo','survival','combo_break','-8.0, 0.0'),
}
MULTI = ['DOBLE BAJA','TRIPLE BAJA','CARNICERÍA','MASACRE','IMPARABLE','ESTO ESTÁ ROTO','QUE ALGUIEN LO PARE']
CATEGORIAS = {
 'Rondas y jefes': ['RONDA (cualquier número)','RONDA SUPERADA','OLA SUPERADA','ARENA DESPEJADA','ARENA (inicio)','SECTOR COMPLETADO','¡JEFE DEL SECTOR!','¡SECTORES LIMPIOS! · VE AL COLOSO','CAPITÁN ABATIDO'],
 'Poderes y mejoras': ['MUERTE INSTANTÁNEA','+40 VIDA','METRALLETA LOCA','BALAS DE FUEGO','TORNADO','LLUVIA DE FUEGO','ESCUDO','MEGABOMBA','BALAS RÁPIDAS','DIMINUTO','RAPIDEZ','SÚPER SALTO','DAÑO DOBLE','FANTASMA','VIDA LLENA','CURA TOTAL','ONDA DE CHOQUE','BALAS EXPLOSIVAS','SEGUNDO ALIENTO · perk adquirido','BALAS DE REBOTE','CADENA DE RAYOS','BALAS DE HIELO','BALAS INCENDIARIAS','¡SINERGIA! INFIERNO','¡SINERGIA! PINBALL','¡SINERGIA! PLASMA','¡SINERGIA! TORMENTA HELADA','¡SINERGIA! CARAMBOLA','¡SINERGIA! VENTISCA'],
 'Modo Caos': ['CARRERA DE CENIZA','ROMPELÍNEAS','GRAVEDAD DE OFERTA','¡NO HAY FRENOS!','FIESTA DE GEMAS','ERROR 404: SERIEDAD','EL CIELO SE CAYÓ','MODO LICUADORA','¡COMBO ABSURDO!','FRECUENCIA 03 · SECRETO','MERCADO DEL CAOS'],
 'Eventos de partida': ['AVISO FINAL · Yo que tú… miraría arriba','¡HORDA!','HORDA SUPERADA','LA HORDA SIGUE','SUMINISTROS','DOBLE PUNTOS','OJO DORADO','¡OJO DORADO ELIMINADO!','SE ESCAPÓ','FRENESÍ','AGUANTASTE','ARMAS DE PARED','MUNICIÓN','CAÍDO DEL CIELO (arma elemental)','TRIPLE BAJA · recompensa de vida','Otros anuncios (sin sonido propio)'],
}
SFX = {'player_hurt':'Jugador herido','player_die':'Muerte del jugador','shield_block':'Escudo bloquea','bash':'Ataque cuerpo a cuerpo','bash_hit':'Golpe conectado','beta_hit':'Impacto confirmado','beta_kill':'Baja confirmada','beta_ready':'Arma lista','weapon_switch':'Cambio de arma','dry_fire':'Sin munición','reload_out':'Retirar cargador','reload_in':'Insertar cargador','reload_slap':'Cerrar recarga','shell_insert':'Introducir cartucho','shell_drop':'Casquillo cae','shotgun_pump':'Bombeo de escopeta','event_horn':'Cuerno de evento','pillar_crack':'Pilar se rompe','wall_break':'Muro se rompe'}

def slug(s):
    return re.sub(r'[^a-z0-9]+','_',unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()).strip('_')

def key_title(title): return 'aviso_'+slug(title)

def catalog(root=None):
    events={k:('Combate y rachas',v[0]) for k,v in DIRECTOS.items()}
    titles={}
    for i,title in enumerate(MULTI,2): events['multi_'+str(i)]=('Multibajas',title)
    special={'MUERTE INSTANTÁNEA':'instant_kill','AVISO FINAL · Yo que tú… miraría arriba':'final_warning','TRIPLE BAJA · recompensa de vida':'triple_vida','SEGUNDO ALIENTO · perk adquirido':'perk_aliento','RONDA (cualquier número)':'ronda','RONDA SUPERADA':'ronda_superada','ARENA (inicio)':'arena_inicio','SECTOR COMPLETADO':'sector_completado','¡JEFE DEL SECTOR!':'jefe_sector','CAÍDO DEL CIELO (arma elemental)':'arma_elemental','Otros anuncios (sin sonido propio)':'otros'}
    for category, names in CATEGORIAS.items():
        for title in names:
            k=special.get(title,key_title(title)); events[k]=(category,title)
            if title not in special: titles[title]=k
    titles.update({'TRIPLE BAJA':'triple_vida','SEGUNDO ALIENTO':'perk_aliento','MUERTE INSTANTÁNEA':'instant_kill','¡JEFE DEL SECTOR!':'jefe_sector'})
    if root:
        for path in sorted((root/'scripts').rglob('*.gd')):
            try: src=path.read_text(encoding='utf-8-sig')
            except (OSError,UnicodeError): continue
            found=re.findall(r'\bannounce\(\s*"([^"\n]+)"',src)
            if path.name in ('pactos.gd','power_drops.gd','power_balloons.gd','survival.gd'):
                found+=re.findall(r'"name"\s*:\s*"([^"\n]+)"',src)
            for t in found:
                if '%' in t or t in titles or t in ('CACERÍA','SOBRECARGA','¡SINERGIA! ','INSPECCIÓN','EVENTO ACTIVO'): continue
                k=key_title(t)
                if k not in events: events[k]=('Otros avisos detectados',t)
                titles[t]=k
    for n in range(1,31): events['ronda_%02d'%n]=('Rondas individuales','RONDA %02d'%n)
    for k,t in SFX.items(): events['efecto_'+k]=('Efectos básicos',t)
    return events,titles

EVENTOS,_=catalog()
