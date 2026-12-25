import json
import re
import uuid

MAX_MESSAGE=128*1024
MAX_CHARS=2000
MAX_LINES=200
MAX_SECONDS=1800

class VoiceError(Exception):
    def __init__(self,code,message):
        super().__init__(message); self.code=code

def uid():
    return str(uuid.uuid4())

def check_id(value):
    if not isinstance(value,str) or str(uuid.UUID(value))!=value:
        raise VoiceError('INVALID_REQUEST','UUID inválido')
    return value

def encode(d):
    b=(json.dumps(d,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode('utf8')
    if len(b)>MAX_MESSAGE:raise VoiceError('LIMIT_EXCEEDED','Mensaje demasiado largo')
    return b

def decode(b):
    if len(b)>MAX_MESSAGE or not b.endswith(b'\n'):raise VoiceError('LIMIT_EXCEEDED','Mensaje inválido')
    d=json.loads(b)
    if not isinstance(d,dict):raise VoiceError('INVALID_REQUEST','Objeto requerido')
    return d

def segments(text):
    if not isinstance(text,str) or not text.strip():raise VoiceError('EMPTY_TEXT','Escribe texto antes de generar')
    if len(text)>MAX_CHARS*20:raise VoiceError('LIMIT_EXCEEDED','Máximo 40.000 caracteres por línea')
    # Prefer sentence boundaries, then whitespace. Never cut a word.
    pending=''
    for sentence in re.split(r'(?<=[.!?…;])\s+|\n+',text.strip()):
        for word in sentence.split():
            if len(word)>MAX_CHARS:raise VoiceError('LIMIT_EXCEEDED','Palabra supera 2.000 caracteres')
            if pending and len(pending)+1+len(word)>MAX_CHARS:
                yield pending;pending=''
            pending=(pending+' '+word).strip()
        if pending:
            yield pending;pending=''
