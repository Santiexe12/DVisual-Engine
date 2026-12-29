"""UI labels are separate from stable anatomical and slot IDs."""
from dvisual_i18n import language
ES={
"front":"Frontal","left":"Perfil izq.","right":"Perfil der.","threeLeft":"¾ izquierda","threeRight":"¾ derecha",
"down":"Hacia abajo","up":"Hacia arriba","nearLeft":"Izq. 20°","nearRight":"Der. 20°","farLeft":"Izq. 60°",
"farRight":"Der. 60°","upLeft":"¾ izq. arriba","upRight":"¾ der. arriba","validation":"Validación",
"smile":"Sonrisa","open":"Boca abierta","pucker":"Fruncir labios","brows":"Elevar cejas","blink":"Parpadeo","frown":"Ceño",
"holdout":"validación","expression":"expresión","forehead":"Frente","brow":"Cejas","eyes":"Ojos","nose":"Nariz",
"cheeks":"Mejillas","mouth":"Boca","jaw":"Mandíbula","ears":"Orejas","hairline":"Línea capilar","temple":"Sien",
"innerBrow":"Inicio","arch":"Arco","outerBrow":"Extremo","innerEye":"Lagrimal","outerEye":"Canto exterior",
"lid":"Párpado sup.","lowerLid":"Párpado inf.","root":"Raíz","bridge":"Puente","tip":"Punta","wing":"Ala",
"base":"Base","cheek":"Mejilla","malar":"Pómulo","corner":"Comisura","upperLip":"Labio sup.","lowerLip":"Labio inf.",
"bow":"Arco","chin":"Mentón","earTop":"Borde sup.","earBase":"Lóbulo","earEdge":"Borde externo",
"ARMED":"Activado","CANDIDATE":"Mantén el dedo","STABLE":"Retira las manos","REVIEW":"Revisa la posición",
"LOST":"Vuelve a activar","CANCELLED":"Inactivo","COMMITTED":"Confirmado","IDLE":"Inactivo","review":"Revisar",
"unresolved":"Ajuste insuficiente","applied":"Aplicado"}
RETAKE={
"duplicate":("imagen repetida","duplicate image"),"hands":("retira las manos","move hands away"),
"multiple_faces":("solo una persona","only one person"),"outside":("centra el rostro","center face"),
"neutral":("relaja el rostro","relax your face"),"pose":("corrige el ángulo","correct the angle"),
"pose_unknown":("verifica la pose","check pose"),"repeat_pose":("cambia el ángulo","change angle"),
"small":("acércate","move closer"),"blur":("ajusta el enfoque","adjust focus"),"light":("ajusta la luz","adjust lighting")}

def label(key):
    if key in RETAKE:return RETAKE[key][int(language()=="en")]
    if language()=="en":return key
    name,_,side=key.partition(".")
    return ES.get(name,name)+{"L":" izq.","R":" der.","":""}[side]
