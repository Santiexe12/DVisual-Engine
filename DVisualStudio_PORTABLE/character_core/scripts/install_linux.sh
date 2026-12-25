#!/bin/sh
# Instala D'Visual Character Core en .venv y MPFB2 fijado en un perfil aislado.
# Uso: sh scripts/install_linux.sh [--blender /ruta/blender] [--bpy-python /ruta/python] [--mpfb-zip archivo.zip]
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
blender="" bpy="" mpfb=""
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || { echo "Falta el valor de $1" >&2; exit 2; }
  case "$1" in
    --blender) blender=$2 ;;
    --bpy-python) bpy=$2 ;;
    --mpfb-zip) mpfb=$2 ;;
    *) echo "Opción desconocida: $1" >&2; exit 2 ;;
  esac
  shift 2
done
"${PYTHON:-python3.11}" -m venv "$root/.venv"
"$root/.venv/bin/python" -m pip install --require-hashes -r "$root/requirements.lock"
"$root/.venv/bin/python" -m pip install --no-deps "$root"
[ -z "$blender" ] || export CHARACTER_CORE_BLENDER="$blender"
[ -z "$bpy" ] || export CHARACTER_CORE_BPY_PYTHON="$bpy"
if [ -n "$mpfb" ]; then "$root/.venv/bin/character-core" setup --from "$mpfb"
else
  echo "Se descargará MPFB2 2.0.18 desde GitHub (unos 46 MB; ocupa unos 76 MB instalado)."
  "$root/.venv/bin/character-core" setup
fi
"$root/.venv/bin/character-core" doctor
