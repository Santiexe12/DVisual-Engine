"""DICCIONARIO MIXAMO (inglés -> español) para el gestor de animaciones de Zombodia.

Cada línea:  inglés | español | nota (opcional)
  - Las notas que empiezan por "⚠" avisan de animaciones que suelen dar problemas en el juego.
  - Las que empiezan por "✔" son consejos de para qué sirve.
Puedes añadir tus propias palabras al final de RAW con el mismo formato.
"""

RAW = """
# ---------------- ARMAS DE FUEGO ----------------
rifle | rifle / fusil | ✔ Para el fusil (y sirve para las 3 armas si no hay otra)
assault rifle | fusil de asalto | ✔ Fusil
gun | arma de fuego |
guns | armas |
pistol | pistola | ✔ Se sostiene parecido a la Uzi
handgun | pistola |
shotgun | escopeta | ✔ Para la escopeta (en el gestor: «Solo para un arma: escopeta»)
smg | subfusil | ✔ Uzi
submachine | subfusil | ✔ Uzi
uzi | uzi |
sniper | francotirador | Se apunta acostado o muy quieto; normalmente no encaja
bazooka | bazuca | ⚠ Se lleva al hombro: no encaja con las armas del juego
rocket | cohete | ⚠ Lanzacohetes: no encaja
launcher | lanzador |
grenade | granada | No hay granadas en el juego (podría usarse para «golpe» o «alertar»)
throw | lanzar |
throwing | lanzando |
toss | lanzar (suave) |
weapon | arma |
armed | armado |
unarmed | sin arma | ✔ Para «reposo» y «caminar» sin arma
gunplay | tiroteo |
firearm | arma de fuego |
ammo | munición |
magazine | cargador |
clip | cargador / clip |
bullet | bala |
barrel | cañón |
trigger | gatillo |
scope | mira telescópica |
sight | mira |
holster | funda (guardar el arma) | ✔ cambiar_arma
holstering | guardando el arma | ✔ cambiar_arma
unholster | sacar el arma | ✔ equipar
pull out | sacar | ✔ equipar
pulling out | sacando | ✔ equipar
put away | guardar | ✔ cambiar_arma
putting away | guardando | ✔ cambiar_arma
draw | desenfundar / tensar | ✔ equipar (o «apuntar» si es con arco)
drawing | desenfundando |
equip | equipar | ✔ equipar
switch | cambiar | ✔ cambiar_arma
swap | intercambiar | ✔ cambiar_arma
pick up | recoger | ✔ equipar
picking up | recogiendo |
grab | agarrar |
# ---------------- DISPARAR ----------------
shoot | disparar | ✔ disparar
shooting | disparando | ✔ disparar
shot | disparo / herido de bala | Si dice «shot» con «death» o «hit», es recibir un disparo
fire | fuego / disparar |
firing | disparando | ✔ disparar
fires | dispara |
recoil | retroceso | ✔ Un disparo: disparar
blast | ráfaga / explosión |
burst | ráfaga |
spray | rociar (ráfaga) |
aim | apuntar | ✔ reposo_arma (o «apuntar» con arco)
aiming | apuntando | ✔ reposo_arma
aimed | apuntado |
reload | recargar | ✔ recargar
reloading | recargando | ✔ recargar
cock | amartillar / bombear | ✔ Escopeta: el gesto de la corredera
pump | bombear (corredera) | ✔ Escopeta
cover | cobertura | ⚠ Animaciones pegado a una pared: el juego no tiene coberturas
peek | asomarse | ⚠ Asomarse desde cobertura: no encaja
blind fire | disparar a ciegas | ⚠ Desde cobertura
hip fire | disparar desde la cadera |
crouch shoot | disparar agachado | ⚠ El juego no tiene agacharse
# ---------------- MOVIMIENTO ----------------
idle | quieto / en reposo | ✔ reposo (con arma: reposo_arma)
breathing | respirando | ✔ reposo
standing | de pie |
stand | estar de pie |
walk | caminar | ✔ caminar
walking | caminando | ✔ caminar
run | correr | ✔ correr
running | corriendo | ✔ correr
jog | trotar | ✔ correr (más suave)
jogging | trotando |
sprint | esprintar (correr a tope) | ✔ correr
sprinting | esprintando |
dash | acelerón |
rush | carrera / embestida |
strafe | moverse de lado | ✔ caminar_izquierda / derecha. Usa «Mirror» para el otro lado
strafing | moviéndose de lado |
sidestep | paso lateral | ✔ caminar_izquierda / derecha o esquivar
side step | paso lateral |
step | paso |
steps | pasos |
stride | zancada |
march | marchar |
marching | marchando | ✔ Soldados: caminar
patrol | patrullar | ✔ Soldados: caminar
patrolling | patrullando |
sneak | sigilo | Camina agachado; casi siempre se ve raro en el juego
sneaking | a hurtadillas |
tiptoe | de puntillas |
limp | cojear | Útil si quieres «caminar herido»
limping | cojeando |
injured | herido |
wounded | herido |
crawl | gatear / arrastrarse | ⚠ El juego no tiene arrastrarse
crawling | arrastrándose | ⚠ No encaja
prone | cuerpo a tierra | ⚠ El juego no tiene tumbarse
crouch | agacharse | ⚠ El juego no tiene agacharse
crouching | agachado | ⚠
crouched | agachado | ⚠
kneel | arrodillarse | ✔ rendirse
kneeling | arrodillado | ✔ rendirse
forward | hacia delante | ✔ …_adelante
forwards | hacia delante |
backward | hacia atrás | ✔ …_atras
backwards | hacia atrás | ✔ …_atras
back | atrás / espalda | Con «hit» o «death» significa espalda
left | izquierda | ✔ …_izquierda
right | derecha | ✔ …_derecha
side | lado |
sideways | de lado |
diagonal | diagonal | Sirve como caminar_izquierda/derecha si no hay otra
arc | en curva | ⚠ Camina en curva girando el cuerpo: choca con el giro del juego. Busca la versión recta
turn | girar | ⚠ Gira el cuerpo: el juego ya gira al personaje. Evítala
turning | girando | ⚠ Evítala
turn left | girar a la izquierda | ⚠ Evítala
turn right | girar a la derecha | ⚠ Evítala
pivot | pivotar | ⚠ Gira sobre sí mismo: evítala
spin | girar en el sitio | ⚠ Solo para reacciones de daño
around | alrededor |
in place | en el sitio | ✔ Marca «In Place» en Mixamo: así no se desplaza ni vuelve atrás
start | empezar (arranque) | ⚠ Solo el arranque del movimiento: no se puede repetir en bucle
starting | arrancando | ⚠
stop | parar (frenada) | ⚠ Solo la frenada: no se puede repetir en bucle
stopping | frenando | ⚠
to | a (transición) | ⚠ «X To Y» es una transición de una pose a otra: no sirve en bucle
transition | transición | ⚠ No sirve en bucle
loop | bucle | ✔ Se repite bien
cycle | ciclo | ✔ Se repite bien
slow | lento |
fast | rápido |
quick | rápido |
casual | relajado |
happy | feliz |
sad | triste |
tired | cansado |
drunk | borracho | Sirve para «aturdido»
old man | anciano |
female | mujer |
male | hombre |
zombie | zombi | ✔ Para los zombis (caminar, atacar, morir)
mutant | mutante | ✔ Para enemigos grandes
monster | monstruo |
creature | criatura |
# ---------------- SALTAR, CAER, ESCALAR ----------------
jump | saltar | ✔ saltar
jumping | saltando | ✔ saltar
hop | saltito |
leap | brinco |
fall | caer | ✔ caer
falling | cayendo | ✔ caer (con «death»: morir)
fall flat | caer de plano |
in air | en el aire |
airborne | en el aire |
land | aterrizar | ✔ aterrizar
landing | aterrizaje | ✔ aterrizar
hard landing | aterrizaje fuerte | ✔ aterrizar
slide | deslizarse | ✔ deslizar
sliding | deslizándose | ✔ deslizar
baseball slide | barrida | ✔ deslizar
roll | rodar | ✔ esquivar (o deslizar)
rolling | rodando |
dive | lanzarse | ✔ esquivar
diving | lanzándose |
climb | trepar | ✔ trepar
climbing | trepando | ✔ trepar
vault | saltar un obstáculo apoyándose | ✔ trepar
vaulting | saltando un obstáculo |
ledge | borde / cornisa | ✔ trepar
hang | colgar |
hanging | colgando | ⚠ Colgado: el juego no lo usa
braced hang | colgado apoyado | ⚠
ladder | escalera de mano | ⚠ El juego no tiene escaleras de mano
over | por encima |
obstacle | obstáculo |
wall | pared |
swim | nadar | ⚠ No hay nado
swimming | nadando | ⚠
# ---------------- CUERPO A CUERPO ----------------
melee | cuerpo a cuerpo | ✔ golpe / atacar
punch | puñetazo | ✔ golpe
punching | dando puñetazos | ✔ golpe
hook | gancho | ✔ golpe
jab | golpe rápido (jab) | ✔ golpe
uppercut | gancho hacia arriba | ✔ golpe
cross | directo (golpe cruzado) |
kick | patada | ✔ golpe
kicking | dando patadas | ✔ golpe
roundhouse | patada giratoria | ✔ golpe
elbow | codazo | ✔ golpe
knee | rodillazo | ✔ golpe
headbutt | cabezazo | ✔ golpe
butt | culatazo (con «rifle») | ✔ golpe con el arma
rifle butt | culatazo | ✔ golpe: el mejor para el protagonista
bash | golpe fuerte | ✔ golpe
smash | golpe aplastante |
slap | bofetada |
combo | combo (varios golpes) | ✔ atacar / golpe
fight | pelear |
fighting | peleando | ✔ en_guardia si es «idle»
boxing | boxeo |
brawl | pelea |
mma | artes marciales mixtas |
martial | marcial |
stab | apuñalar | ✔ atacar
stabbing | apuñalando | ✔ atacar
slash | tajo | ✔ atacar
slashing | dando tajos |
swing | balancear / golpe amplio | ✔ atacar
thrust | estocada | ✔ atacar (lanza)
strike | golpe / ataque | ✔ atacar
attack | ataque / atacar | ✔ atacar
attacking | atacando | ✔ atacar
inward | hacia dentro |
outward | hacia fuera |
downward | hacia abajo |
upward | hacia arriba |
horizontal | horizontal |
vertical | vertical |
chop | tajo de arriba abajo |
cut | corte |
sword | espada | ✔ Guerrero
great sword | mandoble (espada a dos manos) | ✔ Guerrero
katana | katana |
blade | hoja (espada) |
axe | hacha |
mace | maza |
hammer | martillo |
spear | lanza | ✔ Espartano
lance | lanza | ✔ Espartano / jinete
shield | escudo | ✔ Espartano
sword and shield | espada y escudo | ✔ La serie de Mixamo ideal para el espartano
bow | arco | ✔ Arquero
arrow | flecha | ✔ Arquero
archer | arquero |
crossbow | ballesta |
power up | cargar fuerza | ✔ preparar
charge | cargar / embestir | ✔ preparar (o correr si es «charge forward»)
charging | cargando |
wind up | tomar impulso | ✔ preparar
ready | listo | ✔ preparar / en_guardia
casting | lanzar un hechizo | ⚠ Magia: mejor evitarla
spell | hechizo | ⚠ Magia: mejor evitarla
magic | magia | ⚠ Magia: mejor evitarla
# ---------------- DEFENSA ----------------
block | bloquear | ✔ bloquear
blocking | bloqueando | ✔ bloquear
parry | desviar (parada) | ✔ bloquear_golpe
defend | defender | ✔ bloquear
dodge | esquivar | ✔ esquivar
dodging | esquivando | ✔ esquivar
evade | evadir | ✔ esquivar
duck | agacharse rápido | ✔ esquivar
guard | guardia | ✔ en_guardia
stance | postura | ✔ en_guardia
disarm | desarmar | ✔ guardia_rota
disarmed | desarmado | ✔ guardia_rota
# ---------------- RECIBIR DAÑO ----------------
hit | golpe / recibir un golpe | ✔ dano
hits | golpes |
hit reaction | reacción al golpe | ✔ dano
reaction | reacción | ✔ dano
impact | impacto | ✔ dano (con escudo: guardia_rota)
hurt | herido / dolor | ✔ dano
pain | dolor | ✔ dano
damage | daño | ✔ dano
flinch | estremecerse | ✔ dano
shoved | empujado | ✔ dano
pushed | empujado | ✔ dano
knocked | derribado | ✔ dano_fuerte
knockback | retroceso por golpe | ✔ dano_fuerte
knock down | derribo | ✔ dano_fuerte
knockdown | derribo | ✔ dano_fuerte
big hit | golpe grande | ✔ dano_fuerte
kidney | riñón (golpe en el costado) | ✔ dano_fuerte
stomach | estómago | ✔ dano / dano_fuerte
gut | barriga |
head | cabeza |
headshot | disparo en la cabeza | ✔ morir
shoulder | hombro | ✔ dano
leg | pierna | ✔ dano
arm | brazo |
chest | pecho |
from back | desde atrás | ✔ dano_espalda
from behind | por detrás | ✔ dano_espalda
behind | detrás |
stunned | aturdido | ✔ aturdido
stun | aturdir | ✔ aturdido
dizzy | mareado | ✔ aturdido
stagger | tambalearse | ✔ aturdido
staggering | tambaleándose | ✔ aturdido
dazed | aturdido | ✔ aturdido
electrocuted | electrocutado | Sirve para «dano_fuerte»
burning | ardiendo | ⚠ Mejor evitar
# ---------------- MORIR Y LEVANTARSE ----------------
death | muerte | ✔ morir
dying | muriendo | ✔ morir
die | morir | ✔ morir
dead | muerto | ✔ morir
killed | asesinado | ✔ morir
collapse | desplomarse | ✔ morir
falling back death | muerte cayendo de espaldas | ✔ morir
falling forward death | muerte cayendo hacia delante | ✔ morir_espalda
flying back death | muerte saliendo despedido | ✔ morir (golpe fuerte)
dying backwards | muriendo hacia atrás | ✔ morir
getting up | levantándose | ✔ levantarse
get up | levantarse | ✔ levantarse
stand up | ponerse de pie | ✔ levantarse
standing up | poniéndose de pie | ✔ levantarse
rise | alzarse | ✔ levantarse
recover | recuperarse | ✔ levantarse
kip up | levantarse de un salto | ✔ levantarse
revive | revivir | ✔ levantarse
# ---------------- EMOCIONES Y GESTOS ----------------
victory | victoria | ✔ celebrar
cheer | animar / vitorear | ✔ celebrar
cheering | vitoreando | ✔ celebrar
celebrate | celebrar | ✔ celebrar
celebration | celebración | ✔ celebrar
fist pump | puño en alto | ✔ celebrar
dance | baile | celebrar (si encaja con el personaje)
dancing | bailando |
laugh | reír | ✔ celebrar
laughing | riendo | ✔ celebrar
taunt | provocar | ✔ alertar
taunting | provocando | ✔ alertar
yell | gritar | ✔ alertar
yelling | gritando | ✔ alertar
shout | gritar | ✔ alertar
shouting | gritando | ✔ alertar
roar | rugido | ✔ alertar (enemigos grandes)
battlecry | grito de guerra | ✔ alertar
war cry | grito de guerra | ✔ alertar
pointing | señalando | ✔ alertar
point | señalar |
intimidate | intimidar | ✔ alertar
alert | alerta | ✔ alertar
surprised | sorprendido | ✔ alertar
surrender | rendirse | ✔ rendirse
hands up | manos arriba | ✔ rendirse
defeated | derrotado | ✔ rendirse
defeat | derrota | ✔ rendirse
beg | suplicar | ✔ rendirse
terrified | aterrorizado | ✔ panico
scared | asustado | ✔ panico
afraid | con miedo | ✔ panico
fear | miedo | ✔ panico
frightened | asustado | ✔ panico
panic | pánico | ✔ panico
flee | huir | ✔ panico
fleeing | huyendo | ✔ panico
run away | huir corriendo | ✔ panico
cower | encogerse de miedo | ✔ panico (o agacharse en el campesino)
salute | saludo militar | Campesino: saludar
wave | saludar con la mano | ✔ Campesino: saludar
waving | saludando | ✔ Campesino: saludar
greeting | saludo | ✔ Campesino: saludar
talking | hablando | ✔ Campesino: hablar
talk | hablar | ✔ Campesino: hablar
sitting | sentado | ✔ Campesino: sentarse
sit | sentarse | ✔ Campesino: sentarse
working | trabajando | ✔ Campesino: trabajar
digging | cavando | ✔ Campesino: trabajar
sweeping | barriendo | ✔ Campesino: trabajar
hammering | martillando | ✔ Campesino: trabajar
praying | rezando |
look around | mirar alrededor | ✔ reposo
looking around | mirando alrededor | ✔ reposo
waiting | esperando | ✔ reposo
bored | aburrido | ✔ reposo
thinking | pensando | ✔ reposo
weight shift | cambiar el peso de pierna | ✔ reposo
# ---------------- MÁS PALABRAS DE TIROTEO Y SOLDADOS ----------------
stable | estable |
revolver | revólver | ✔ Se sostiene como la pistola (Uzi)
dual | doble (dos armas) | ⚠ Dos armas a la vez: el juego usa una
akimbo | dos armas a la vez | ⚠ No encaja
one handed | a una mano | ✔ Uzi
two handed | a dos manos | ✔ Fusil / escopeta
iron sights | mira de hierro (apuntar con la mira) | ✔ reposo_arma / disparar
ironsights | mira de hierro | ✔ reposo_arma / disparar
tactical | táctico | ✔ Postura militar: encaja con el arma
swat | SWAT (policía táctica) | ✔ Postura con arma
military | militar |
soldier | soldado | ✔ Soldados
police | policía |
cowboy | vaquero | Pistola al estilo vaquero
gunslinger | pistolero |
overhead | por encima de la cabeza |
standing shoot | disparar de pie | ✔ disparar
kneeling shoot | disparar arrodillado | ⚠ El juego no tiene arrodillarse para disparar
kneeling shooting | disparando arrodillado | ⚠ No encaja
crouching shooting | disparando agachado | ⚠ No encaja
run forward | correr hacia delante | ✔ correr
walk forward | caminar hacia delante | ✔ caminar_adelante
walk backward | caminar hacia atrás | ✔ caminar_atras
walk backwards | caminar hacia atrás | ✔ caminar_atras
run backward | correr hacia atrás | ✔ caminar_atras (rápido)
run backwards | correr hacia atrás | ✔ caminar_atras (rápido)
strafe left | moverse a la izquierda | ✔ caminar_izquierda
strafe right | moverse a la derecha | ✔ caminar_derecha
left strafe | moverse a la izquierda | ✔ caminar_izquierda
right strafe | moverse a la derecha | ✔ caminar_derecha
firing rifle | disparando el fusil | ✔ disparar
shot in the back | disparo por la espalda | ✔ dano_espalda o morir_espalda
shot and fall | disparado y cae | ✔ morir
hit reaction | reacción al golpe | ✔ dano
# ---------------- OTRAS PALABRAS ----------------
with | con |
and | y |
of | de |
the | el / la |
a | un / una |
on | sobre |
up | arriba |
down | abajo |
high | alto |
low | bajo |
heavy | pesado |
light | ligero |
big | grande |
small | pequeño |
long | largo |
short | corto |
mirror | espejo (lado contrario) | ✔ Casilla de Mixamo para tener la versión del otro lado
mirrored | invertido |
variation | variante | ✔ Variante: dano_2, atacar_2…
pose | pose (quieta, sin movimiento) | ⚠ Es una pose fija, no una animación
t pose | pose en T | ⚠ Sin movimiento
"""

GLOSSARY: dict[str, tuple[str, str]] = {}
for _line in RAW.splitlines():
    _line = _line.strip()
    if not _line or _line.startswith("#"):
        continue
    _parts = [part.strip() for part in _line.split("|")]
    while len(_parts) < 3:
        _parts.append("")
    GLOSSARY[_parts[0].lower()] = (_parts[1], _parts[2])

_LONGEST = max(len(key.split()) for key in GLOSSARY)


def translate(words: str) -> tuple[str, list[str]]:
    """'pistol walk arc' -> ('pistola · caminar · en curva', ['⚠ arc: Camina en curva…'])."""
    tokens = [token for token in words.lower().split() if token]
    parts: list[str] = []
    notes: list[str] = []
    i = 0
    while i < len(tokens):
        matched = False
        for size in range(min(_LONGEST, len(tokens) - i), 0, -1):
            phrase = " ".join(tokens[i:i + size])
            if phrase in GLOSSARY:
                spanish, note = GLOSSARY[phrase]
                parts.append(spanish)
                if note:
                    notes.append(f"{phrase}: {note}")
                i += size
                matched = True
                break
        if not matched:
            if not tokens[i].isdigit():
                parts.append(tokens[i] + "?")
            i += 1
    # Primero los avisos (⚠), luego los consejos.
    notes.sort(key=lambda text: 0 if "⚠" in text else 1)
    return " · ".join(parts), notes


def search(text: str) -> list[tuple[str, str, str]]:
    """Busca en inglés o en español (para la ventana del diccionario)."""
    query = text.lower().strip()
    results = []
    for english, (spanish, note) in sorted(GLOSSARY.items()):
        if not query or query in english or query in spanish.lower() or query in note.lower():
            results.append((english, spanish, note))
    return results
