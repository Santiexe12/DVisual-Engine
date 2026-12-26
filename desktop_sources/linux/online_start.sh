#!/bin/sh
# This is invoked by the graphical desktop entry, never requires a terminal.
set -eu
umask 077
base=/opt/dvisual-studio
state="${XDG_DATA_HOME:-$HOME/.local/share}/DVisualDesktop/online"
mkdir -p "$state"
hash=$(sha256sum "$base/SUITE_MANIFEST.json"|cut -c1-64)
dest="$state/0.23-$hash"
log="$state/setup.log"
stage=
cleanup(){ if [ -n "$stage" ] && [ -d "$stage" ]; then rm -rf -- "$stage"; fi; }
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
error(){ zenity --error --title="D’Visual Studio" --width=480 --text="$1\nRegistro: $log" 2>/dev/null || true; exit 1; }
# Development-only cache: still verifies all sizes and SHA-256, never skips preflight.
cache=${DV_VERIFIED_DEPENDENCY_CACHE:-}
repair=0
if [ "${1:-}" = --repair ]; then repair=1; shift; fi
if [ "$repair" = 0 ] && [ -f "$dest/.online-ready" ] && [ -x "$dest/DVisualStudio" ]; then exec "$dest/DVisualStudio" "$@"; fi
exec 9>"$state/setup.lock"
flock -n 9 || error 'Ya hay una preparación de DVisual Studio en curso.'
if [ "$repair" = 0 ] && [ -f "$dest/.online-ready" ] && [ -x "$dest/DVisualStudio" ]; then exec 9>&-; exec "$dest/DVisualStudio" "$@"; fi
if [ -z "$cache" ]; then
 zenity --question --title="D’Visual Studio — preparación inicial" --width=490 --text="D’Visual descargará las bibliotecas de sus proveedores originales (aprox. 580 MB). Necesitas conexión a Internet y al menos 3 GB libres. No se instalará Python global ni se enviarán tus proyectos. ¿Continuar?" || exit 0
fi
if [ "$(df -Pk "$state" | awk 'END{print $4}')" -lt 2600000 ]; then error 'No hay suficiente espacio libre para preparar el entorno privado (3 GB recomendados).'; fi
stage=$(mktemp -d "$state/stage.XXXXXXXX")
status="$stage/.prepare-status"
: > "$log"
export PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE TCL_LIBRARY TK_LIBRARY QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH QT_QPA_PLATFORM
# Values substituted by the build from the locked manifest, not user input.
python_name='@PYTHON_NAME@'
python_url='@PYTHON_URL@'
python_sha='@PYTHON_SHA256@'
python_size='@PYTHON_SIZE@'
provision(){
 set -eu
 echo 'Copiando y verificando aplicación...' > "$status"
 cp -a "$base/." "$stage/"
 # Manifest protects all app code before executing it. sha256sum syntax is produced by the package builder.
 (cd "$stage"; sha256sum --quiet -c APP_SHA256.txt)
 echo 'Descargando intérprete privado...' > "$status"
 archive="$stage/python.tar.gz"
 if [ -n "$cache" ]; then cp "$cache/$python_name" "$archive"; else
  curl --fail --location --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 30 --max-time 900 --output "$archive" "$python_url"
 fi
 [ "$(stat -c%s "$archive")" = "$python_size" ]
 printf '%s  %s\n' "$python_sha" "$archive" | sha256sum --check --status
 tar -xzf "$archive" -C "$stage"; rm -- "$archive"
 mv "$stage/python" "$stage/runtime"
 py="$stage/runtime/bin/python3.11"
 if [ -n "$cache" ]; then "$py" -I -B "$stage/desktop/runtime_prepare.py" --cache "$cache" --status "$status"; else "$py" -I -B "$stage/desktop/runtime_prepare.py" --status "$status"; fi
 echo 'Prueba real: Qt, Tk, multimedia e identidad...' > "$status"
 "$stage/DVisualStudio" --check --mode startup --report "$state/preflight.json"
 rm -f "$status"
 touch "$stage/.online-ready"
}
# Launch worker separately so the desktop remains responsive and error report is available.
(provision) >>"$log" 2>&1 &
pid=$!
if [ -n "$cache" ]; then
 wait "$pid" || error 'La preparación no se completó. Se conserva la instalación previa.'
else
 (
 while kill -0 "$pid" 2>/dev/null; do
  printf '# %s\n' "$(cat "$status" 2>/dev/null || printf 'Preparando entorno privado...')"
  sleep 1
 done
 ) | zenity --progress --pulsate --no-cancel --auto-close --title="D’Visual Studio" --width=540 --text="Preparando entorno privado..." >/dev/null 2>&1 || true
 wait "$pid" || error 'No se pudo preparar DVisual Studio. Comprueba Internet, espacio libre y el registro. Se conserva la instalación previa.'
fi
# Install transaction: backup prior tree and restore if move fails.
backup=
if [ -e "$dest" ]; then
 if [ ! -f "$dest/.online-ready" ] || [ -L "$dest" ]; then error 'La ruta existente no pertenece a DVisual Studio.'; fi
 backup="$state/backup-$(date +%s)-$$"
 mv "$dest" "$backup" || error 'No se pudo respaldar la instalación anterior.'
fi
if ! mv "$stage" "$dest"; then
 if [ -n "$backup" ]; then mv "$backup" "$dest" || true; fi
 error 'No se pudo completar el reemplazo. Consulta el registro.'
fi
stage=
exec 9>&-
exec "$dest/DVisualStudio" "$@"
