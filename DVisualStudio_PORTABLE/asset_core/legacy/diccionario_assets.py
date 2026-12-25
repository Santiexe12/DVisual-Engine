"""DICCIONARIO DE LA BIBLIOTECA DE ASSETS (modelos 3D, texturas y sonidos).

Lo usa biblioteca_assets.py para entender qué es cada archivo que descargas, aunque venga en
inglés, con mayúsculas, guiones, números o palabras de relleno ("lowpoly", "free", "pack"...).

Cada línea de RAW:   palabras en inglés (o variantes) | palabra(s) en español | nota
  · La parte en español son las palabras "canónicas" con las que se compara contra el catálogo
    del juego (los nombres y descripciones de los LEEME). Varias separadas por "/".
  · Se puede buscar en los dos sentidos: search("roble") o search("oak").

Puedes añadir líneas tú: el programa las lee al arrancar. Si una palabra aparece dos veces, se
juntan los significados.
"""

import re
import unicodedata

RAW = r"""
# --- NATURALEZA ---------------------------------------------------------------------------------
tree, trees, arbre, baum | arbol | árbol genérico
oak, oaktree, quercus | roble/arbol | copa redonda
pine, pinetree, stone pine, umbrella pine, pinus | pino/arbol | el piñonero tiene copa plana
fir, spruce, conifer, evergreen | pino/arbol | conífera: lo más parecido es el pino
cypress, cupressus, italian cypress, column tree | cipres/arbol | alto y estrecho
olive, olive tree, olea | olivo/arbol | tronco retorcido, copa plateada
birch, maple, elm, ash tree, beech, chestnut, linden, poplar, willow | arbol | otros árboles de hoja
palm, palmtree, palm tree | arbol | palmera (no pega mucho en Grecia)
dead tree, deadtree, dry tree, bare tree, withered | arbol/seco | árbol seco
trunk, log, stump, tree stump | tronco/madera | tronco
branch, twig, stick | rama/madera | rama
bush, shrub, shrubbery, hedge, boxwood, foliage clump | arbusto | arbusto
grass, grasses, tuft, grass tuft, grass clump, turf, lawn | hierba | mata de hierba
weed, weeds, clover | hierba | hierbajos
reed, reeds, cattail, bulrush | junco/hierba | juncos del estanque
fern, ferns | helecho/arbusto | helecho
wheat, grain, barley, rye, crop, crops, cereal, corn field | trigo/cultivo | trigal
corn, maize | cultivo | maíz
hay, haystack, hay bale, straw bale | heno/paja | heno
straw, thatch | paja | paja
flower, flowers, blossom, bloom | flor | flor
poppy, poppies, papaver, red flower | amapola/flor | amapola
daisy, tulip, rose, lily, sunflower, lavender, wildflower | flor | otras flores
lily pad, lilypad, water lily, nenuphar | nenufar | nenúfar
mushroom, fungus, shroom | seta | seta
rock, rocks, stone, stones, pebble, pebbles | piedra/roca | piedra
boulder, boulders, big rock, large rock, crag | penasco/roca/piedra | peñasco
cliff, cliffs, rockface, crag wall | roca/acantilado | pared de roca
mountain, mountains, peak, hill, hills, mesa | montana/colina | montaña
volcano | montana/volcan | volcán
ground, terrain, soil, dirt, earth, mud | suelo/tierra | suelo
sand, beach, dune | arena | arena
grassland, meadow, field | pradera/cesped | pradera
water, pond, lake, puddle | agua/estanque | agua
river, stream, creek | agua/rio | río
sea, ocean, waves | mar | mar
lava, magma | lava | lava
ice, snow, frozen | hielo/nieve | nieve y hielo
cloud, clouds, cumulus | nube | nube
sky, skybox, skydome | cielo | cielo

# --- EDIFICIOS Y MUNDO ----------------------------------------------------------------------------
house, home, cottage, building, dwelling | casa | casa
hut, shack, cabin, shed, hovel | choza/casa | choza
village, town, hamlet | pueblo/aldea | pueblo
tower, turret, spire | torre | torre
watchtower, watch tower, lookout, guard tower | torre_vigia/torre | torre de vigía
castle, fortress, fort, citadel, keep, stronghold | fortaleza/castillo | fortaleza
wall, walls, rampart, battlement | muro/muralla | muro
low wall, dry wall, stone wall, drywall | muro_bajo/muro | murete
fence, picket, railing, palisade fence | cerca/valla | cerca
palisade, stockade, log wall, spike wall | empalizada | empalizada
gate, portcullis, door, doorway, gateway | puerta | puerta
portal, warp gate, world gate, stargate | puerta_mundos/puerta/portal | puerta entre mundos
arch, archway, arc | arco | arco
bridge | puente | puente
stairs, staircase, steps, stairway | escalera | escalera
ramp, slope | rampa | rampa
roof, rooftop, tiles | tejado | tejado
window | ventana | ventana
column, pillar, pilaster, colonnade | columna/pilar | columna
broken column, ruined column, fallen column | columna/ruina | columna rota
ruin, ruins, ruined, debris, rubble, broken | ruina | ruinas
temple, shrine, pantheon, parthenon | templo | templo (edificio, sin rito)
obelisk, monolith, menhir, standing stone | obelisco | obelisco
statue, sculpture, bust, monument | estatua | estatua
colossus, giant statue, huge statue, titan statue | coloso/estatua | el Coloso
head, skullhead, giant head, stone head | cabeza | cabeza
hand, palm, fingers | mano | mano
arm, forearm, limb | brazo | brazo
fallen arm, broken arm, giant arm | brazo_caido/brazo | brazo caído
torso, chest, body | torso | torso
aqueduct | acueducto | acueducto
well, water well | pozo | pozo
fountain, water fountain, basin, birdbath | fuente | fuente para beber
milestone, mile marker, waystone, marker stone, boundary stone, road marker | hito | hito del camino
signpost, sign, road sign, waymarker | cartel/hito | cartel
lamp, lamppost, lamp post, streetlight, street lamp, lantern post | farol | farol
lantern, oil lamp | farol/antorcha | farol de mano
torch, torches, brazier | antorcha | antorcha
campfire, bonfire, firepit, fire pit | hoguera/fuego | hoguera
forge, smithy, furnace | fragua | fragua
anvil | yunque | yunque
market, stall, market stall, booth, stand, kiosk | puesto/mercado | puesto del mercado
tent, pavilion, awning | tienda/toldo | tienda
stable, barn | establo | establo
mill, windmill | molino | molino
ground tile, floor tile, floor, platform | suelo/plataforma | suelo
city block, skyscraper, tower block | bloque/edificio | edificio grande

# --- OBJETOS ------------------------------------------------------------------------------------
amphora, amphorae, vase, jar, urn, pot, pottery, clay pot, jug, pithos | anfora | ánfora de barro
oil, olive oil, lamp oil | aceite | aceite
oil jar, oil amphora, oil pot, oil vase | anfora_aceite/anfora/aceite | ánfora de aceite
barrel, keg, cask | barril | barril
crate, box, wooden box, chest crate | caja | caja
supply crate, supply box, loot crate, airdrop, ammo box, ammo crate | caja_suministros/caja | caja de suministros
chest, treasure chest, trunk chest | cofre/caja | cofre
sack, sacks, bag, grain sack, flour sack | sacos | sacos
table, desk, workbench | mesa | mesa
bench, seat | banco | banco
chair, stool | silla | silla
bed | cama | cama
cart, wagon, cartwheel | carro | carro
wheelbarrow, barrow | carretilla | carretilla
bicycle, bike, stick bike | bici_palos/bici | bici
weapon rack, armory, rack | armero | armero
training dummy, dummy, scarecrow, target dummy | muneco | muñeco de práctica
pavise, mantlet, wooden shield wall, cover board, wooden cover | paves | pavés para cubrirse
gem, gemstone, crystal, jewel, diamond, ruby, emerald | gema | gema
skull, skulls, cranium | calavera | calavera
energy skull, glowing skull | calavera_energia/calavera | calavera de energía
bone, bones, femur | hueso | hueso
helmet, helm, casque | casco | casco
banner, flag, standard, pennant | estandarte/tela | estandarte
cloth, fabric, tapestry | tela | tela
stake, burnt stake, wooden stake | estaca | estaca
barricade, cheval de frise, czech hedgehog, roadblock | barricada | barricada
spikes, spike trap, trap | pinchos/trampa | trampa de pinchos
catapult, trebuchet, ballista, siege engine | catapulta | catapulta
plaque, plate, wall plate, wall buy | placa_arma/placa | placa de pared
rope | cuerda | cuerda
chain, chains | cadena | cadena
bucket | cubo | cubo
ladder | escalera_mano | escalera de mano
coin, coins, gold | moneda | moneda

# --- ARMAS Y EQUIPO -----------------------------------------------------------------------------
gun, firearm, weapon | arma | arma
pistol, handgun, revolver, glock, colt | arma/pistola | pistola
rifle, assault rifle, ak47, ak, m4, ar15, carbine | fusil/arma | fusil
smg, uzi, submachine, mp5, machine pistol | uzi/arma | subfusil
shotgun, pump shotgun, pump action, pump-action, scattergun, boomstick | escopeta/arma | escopeta
sniper, sniper rifle | fusil/arma | francotirador
arms, hands, fps arms, first person arms, viewmodel | brazos | brazos en primera persona
sword, blade, gladius, xiphos, longsword, katana, sabre, saber | espada | espada
spear, lance, pike, javelin, dory, polearm | lanza | lanza
shield, buckler, aspis, hoplon, scutum | escudo | escudo
bow, longbow, recurve, crossbow | arco_arma/arco | arco (de tirar flechas)
arrow, arrows, bolt | flecha | flecha
axe, hatchet | hacha | hacha
hammer, mace, club | martillo/maza | martillo
dagger, knife | daga | daga
armor, armour, breastplate, cuirass | armadura | armadura

# --- PERSONAJES Y CRIATURAS ---------------------------------------------------------------------
character, char, human, person, man, woman, npc | personaje | personaje
player, hero, protagonist, survivor | jugador | protagonista
peasant, villager, farmer, commoner, citizen | campesino | campesino
zombie, zombi, undead, ghoul, walker | zombi | zombi
mayan, maya, aztec | maya/zombi | zombi maya
jaguar | jaguar | jaguar
priest, shaman, cultist | sacerdote | sacerdote
jade | jade | jade
runner, fast zombie, sprinter | corredor | corredor
tank, brute, big zombie, juggernaut | tanque | tanque
spitter, acid | escupidor | escupidor
eye, eyeball, eye monster, beholder | ojo | criatura de ojo
floating eye, flying eye | ojo_flotante/ojo | ojo flotante
titan, giant titan, colossal titan, giant boss, golem | titan/jefe | el Titán de las oleadas
knight, armored knight, medieval knight, paladin, crusader | caballero/armadura | caballero aliado
trojan horse, wooden horse, giant horse, siege horse | caballo_troya/caballo | caballo de Troya
exploding eye,  exploding, explosive eye, explosive, bomber, kamikaze, suicide eye | ojo_explosivo/ojo/explosivo | ojo explosivo
eye mass, flesh mass | masa_de_ojos/ojo | masa de ojos
watcher, sentinel, lookout monster | vigia | vigía
spartan, hoplite, greek soldier, greek warrior, phalanx | espartano | espartano
knight, paladin, crusader, caballero, templar | caballero | caballero
warrior, soldier, swordsman, legionary, gladiator | guerrero/soldado | guerrero
archer, bowman, ranger, marksman | arquero | arquero
rider, horseman, cavalry, knight on horse | jinete | jinete
horse, stallion, mare, pony, steed | caballo | caballo
trojan horse, wooden horse | caballo_troya/caballo | caballo de Troya
boss, mini boss, miniboss, elite | jefe | jefe
final boss, big boss | jefe_final/jefe | jefe final
titan, giant, cyclops, colossus monster | titan | titán
devourer, sea monster, leviathan, kraken | devorador | El Devorador
chicken, hen, rooster | gallina | gallina
dog, hound, puppy | perro | perro
bird, birds, crow, pigeon, seagull, sparrow | pajaro | pájaro
butterfly, butterflies, moth | mariposa | mariposa

# --- TEXTURAS -----------------------------------------------------------------------------------
texture, tex, material, mat | textura | textura
albedo, basecolor, base color, diffuse, color, colour, col, diff | color_base | la textura de color
normal, normalmap, normal map, nrm, nor, normalgl, normal gl, normaldx | normal | relieve (_normal)
roughness, rough, rgh | rugosidad | no se usa
metallic, metalness, metal | metal | no se usa
ao, ambientocclusion, ambient occlusion, occlusion | oclusion | no se usa
height, displacement, disp, bump | altura | no se usa
marble | marmol | mármol
cobble, cobblestone, cobbles, paving, pavement, paved | empedrado/camino | empedrado
path, road, trail | camino | camino
brick, bricks | ladrillo/muro | ladrillo
plaster, stucco, whitewash | yeso/casa_pared | yeso
wood, wooden, planks, plank, timber, lumber | madera | madera
roof tiles, rooftiles, tile roof, terracotta | tejado | tejas
moss, mossy | musgo | musgo
concrete, cement | hormigon | hormigón
metal plate, steel, iron, rust, rusty | metal/oxido | metal

# --- SONIDOS ------------------------------------------------------------------------------------
shot, shoot, gunshot, fire, firing, bang | disparo/shoot | disparo
reload, reloading, magazine, mag | recarga/reload | recarga
empty, dry fire, click empty | dry_fire | sin balas
footstep, footsteps, step, steps, walk | step/paso | paso
jump | jump/salto | salto
land, landing | land | aterrizar
hit, impact, punch, thud | impact/golpe | impacto
explosion, explode, blast, boom | explosion/meteor_impact | explosión
scream, shout, yell | grito | grito
groan, moan | groan/gemido | gemido
growl, roar | roar/rugido | rugido
death, die, dying | die/muerte | muerte
hurt, pain, ouch | hurt/dolor | dolor
pickup, pick up, collect, item | pickup | recoger
click, button, ui, menu | ui_click | interfaz
hover | ui_hover | interfaz
ambient, ambience, atmosphere, background | ambient/ambiente | ambiente
birds chirping, birdsong, chirp | pajaros/forest_birds | pájaros
crow caw, caw | pajaros | cuervo
door open, door creak, creak | gate_open/creak | puerta
door close, slam | gate_close | puerta
sword slash, slash, swing, whoosh | sword_hit/bash | espadazo
sword clash, metal clang, clang | shield_block/sword_hit | choque de metal
arrow, bow release, twang | bow_shot/arrow_hit | arco
horse neigh, neigh, whinny | horse_neigh | relincho
hooves, gallop, horse steps | hoof | cascos
crowd, cheering, cheer | crowd_cheer | público
firework, fireworks | firework | fuegos artificiales
fireball, flame, burn, burning | fireball/lava_burn | fuego
heartbeat, heart beat | heartbeat | latido
glitch, static | glitch | interferencia
crack, cracking, crumble, rubble fall | pillar_crack/wall_break | crujido
bark, barking | perro | ladrido
cluck, chicken cluck | gallina | gallina
countdown, tick, beep | countdown_tick | cuenta atrás
music, soundtrack, theme, bgm, song, score, loop, track | musica/tema | música
menu music, main menu, title theme, intro, title | menu/musica | música del menú
epic, battle music, combat music, action music, boss music | juego/musica | música de combate
forest, nature, peaceful, calm, relaxing | bosque/musica | música tranquila
tower, medieval, orchestral, orchestra, cinematic | torre/musica | música orquestal
zombie, zombie growl, undead, ghoul, walker | zombie/gruñido | zombi
zombie attack, zombie bite, bite, chomp | zombie_attack | mordisco
zombie die, zombie death, zombie dying | zombie_die | muerte de zombi
zombie hurt, zombie pain, zombie hit | zombie_hurt | zombi herido
player hurt, grunt, male pain, male hurt | player_hurt | jugador herido
player die, male death, male die | player_die | jugador muere
boss, boss roar, monster roar, beast, creature | boss_roar/eye_attack | rugido de jefe
monster, monster hurt, creature hurt | eye_hurt | criatura
shotgun, shotgun blast, 12 gauge | shotgun_shot | escopeta
shotgun pump, pump, cock, rack | shotgun_pump | corredera
uzi, smg, submachine, machine gun, automatic | uzi_shot | subfusil
rifle, assault rifle, ak47, m4 | shoot | fusil
pistol, handgun, 9mm | shoot | pistola
reload out, mag out, clip out | reload_out | recarga
reload in, mag in, clip in, mag insert | reload_in | recarga
shell, shell casing, casing, brass | shell_drop/shell_insert | casquillo
weapon switch, equip, draw weapon, holster | weapon_switch | cambiar de arma
coin, coins, cash, buy, purchase, cash register, shop | buy | comprar
error, denied, no money, fail, buzzer, wrong | no_money | sin dinero
combo, combo up, streak, level up, power up | combo_up | combo
combo break, combo fail | combo_break | combo roto
achievement, unlock, unlocked, trophy, success, win | achievement | logro
horn, war horn, alarm, siren, warning | event_horn | cuerno
crate, chest open, box open, supply drop | crate_open | caja
lava, magma, sizzle | lava_burn | lava
rain, storm, thunder, wind | ambient | ambiente
war cry, battle cry, charge, yell charge | war_cry | grito de guerra
creak, wood creak, wooden | wood_creak | madera
trapdoor, hatch | trapdoor | trampilla
swoosh, whoosh, dash, slide | slide | deslizar
glass, shatter, break, smash | wall_break | romper
spear, spear thrust, stab | spear_thrust | lanza
shield, shield block, shield hit | shield_block | escudo
hoe, dig, digging, farm | hoe | azada
gasp, scared, afraid, villager scream | villager_gasp | susto
chicken, hen | gallina | gallina
dog, dog bark, woof | perro | perro
bike, bicycle, bell, ring, bike bell | bike_bell | campanilla
statue, rumble, earthquake, shake | statue_twitch | temblor
meteor, meteorite, falling, whistle | meteor_whistle | meteorito
gem, crystal, gem pickup, magic pickup, sparkle | gem_pickup | gema
restore, restoration, magic, heal, healing | world_restore | restaurar
countdown beep, count, three two one | countdown_tick | cuenta
start, match start, begin, go | match_start | empezar
"""

## Palabras de relleno que no dicen qué es el objeto (se ignoran al comparar).
NOISE = {
    "lowpoly", "low", "poly", "highpoly", "high", "hd", "4k", "2k", "1k", "8k", "pbr", "free", "pack", "asset",
    "assets", "model", "models", "mesh", "3d", "game", "ready", "stylized", "stylised", "cartoon", "toon",
    "realistic", "fbx", "glb", "gltf", "obj", "blend", "v1", "v2", "v3", "final", "new", "old", "copy",
    "variant", "var", "lod0", "lod1", "lod2", "lod", "sm", "skm", "geo", "the", "a", "of", "with", "and",
    "by", "for", "kit", "set", "collection", "export", "textured", "untextured", "rigged", "animated",
    "medieval", "fantasy", "greek", "ancient", "simple", "basic", "small", "big", "large", "tiny", "huge",
    "de", "la", "el", "los", "las", "con", "y", "del", "un", "una", "sketchfab", "kenney", "quaternius",
    "jpg", "jpeg", "png", "webp", "tga", "tif", "tiff", "exr", "wav", "ogg", "mp3", "flac", "zip", "rar",
    "polyhaven", "ambientcg", "cc0", "tripo", "tripo3d", "meshy", "unity", "unreal", "ue", "ue4", "ue5",
}
## Palabras que, si están, avisan de algo (no cambian la clasificación).
WARN_WORDS = {
    "rigged": "Trae esqueleto (rig).", "animated": "Trae animaciones.", "highpoly": "Muchos polígonos.",
    "scan": "Escaneo: suele tener muchísimos polígonos.", "photogrammetry": "Fotogrametría: muy pesado.",
}


def normalize(text: str) -> str:
    """minúsculas, sin acentos, separadores como espacios y camelCase separado."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("ñ", "n")
    text = re.sub(r"[_\-.+()\[\]{},;:!?'\"/\\]+", " ", text)
    text = re.sub(r"(\d+)", r" \1 ", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse() -> tuple[dict[str, set[str]], dict[str, str], list[tuple[str, str, str]]]:
    words: dict[str, set[str]] = {}
    notes: dict[str, str] = {}
    entries: list[tuple[str, str, str]] = []
    for line in RAW.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) < 2:
            continue
        english, spanish = parts[0], parts[1]
        note = parts[2] if len(parts) > 2 else ""
        canon = {normalize(word).replace(" ", "_") for word in spanish.split("/") if word.strip()}
        entries.append((english, spanish, note))
        for variant in english.split(","):
            key = normalize(variant)
            if key:
                words.setdefault(key, set()).update(canon)
                notes.setdefault(key, note)
        for word in canon:   # las palabras en español también se reconocen a sí mismas
            words.setdefault(word.replace("_", " "), set()).add(word)
            words.setdefault(word, set()).add(word)
    return words, notes, entries


WORDS, NOTES, ENTRIES = _parse()
MAX_PHRASE = max(len(key.split()) for key in WORDS)


def concepts(text: str) -> tuple[list[str], list[str]]:
    """Palabras canónicas en español de un nombre (y las palabras que no se entendieron).

    Busca primero frases largas ("stone pine", "oil jar") y luego palabras sueltas; quita
    plurales ingleses sencillos ("pines" -> "pine")."""
    tokens = [token for token in normalize(text).split() if token not in NOISE and not token.isdigit()]
    found: list[str] = []
    unknown: list[str] = []
    i = 0
    while i < len(tokens):
        matched = False
        for size in range(min(MAX_PHRASE, len(tokens) - i), 0, -1):
            phrase = " ".join(tokens[i:i + size])
            candidates = [phrase]
            if size == 1 and phrase.endswith("es"):
                candidates.append(phrase[:-2])
            if size == 1 and phrase.endswith("s"):
                candidates.append(phrase[:-1])
            for candidate in candidates:
                if candidate in WORDS:
                    for word in sorted(WORDS[candidate]):
                        if word not in found:
                            found.append(word)
                    i += size
                    matched = True
                    break
            if matched:
                break
        if not matched:
            if len(tokens[i]) > 2:
                unknown.append(tokens[i])
            i += 1
    return found, unknown


def translate(text: str) -> str:
    """Traducción corta para mostrar al lado del nombre: 'Oak_Tree_LowPoly' -> 'roble, arbol'."""
    found, _unknown = concepts(text)
    return ", ".join(word.replace("_", " ") for word in found) if found else "?"


def warnings(text: str) -> list[str]:
    tokens = set(normalize(text).split())
    return [message for word, message in WARN_WORDS.items() if word in tokens]


def search(text: str) -> list[tuple[str, str, str]]:
    """Entradas del diccionario que contienen el texto (en inglés o en español)."""
    needle = normalize(text)
    return [entry for entry in ENTRIES if needle in normalize(entry[0]) or needle in normalize(entry[1])]


if __name__ == "__main__":
    import sys
    query = " ".join(sys.argv[1:]) or "oak"
    for english, spanish, note in search(query):
        print(f"{english:50} → {spanish:28} {note}")
    print(f"\n{len(ENTRIES)} entradas, {len(WORDS)} palabras y frases reconocidas.")
