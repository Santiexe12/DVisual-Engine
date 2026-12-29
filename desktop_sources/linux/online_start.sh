#!/bin/sh
# This is invoked by the graphical desktop entry, never requires a terminal.
set -eu
umask 077
base=/opt/dvisual-studio
state="${XDG_DATA_HOME:-$HOME/.local/share}/DVisualDesktop/online"
mkdir -p "$state"
# Same per-user locale as the Python workspace.
preference="${XDG_DATA_HOME:-$HOME/.local/share}/DVisualDesktop/language.txt"
case "${DV_LANGUAGE:-}" in es|en) ;; *) DV_LANGUAGE=es; if [ -f "$preference" ]; then saved=$(head -c 16 "$preference" 2>/dev/null | tr -d '\r\n'); case "$saved" in es|en) DV_LANGUAGE=$saved;; esac; fi;; esac
export DV_LANGUAGE
dv_text(){
 if [ "$DV_LANGUAGE" = en ]; then
  case "$1" in
   Continuar) printf "%s" Continue; return;;
   No) printf "%s" No; return;;
   Registro) printf "%s" Log; return;;
   Descarga) printf "%s" Download; return;;
   'No se pudo') printf "%s" 'Could not complete'; return;;
   'Ya hay una preparación de DVisual Engine en curso.') printf "%s" 'DVisual Engine preparation is already running.'; return;;
   'No hay suficiente espacio libre para preparar el entorno privado (3 GB recomendados).') printf "%s" 'Not enough free space to prepare the private environment (3 GB recommended).'; return;;
   'Copiando y verificando aplicación...') printf "%s" 'Copying and verifying application...'; return;;
   'Descargando intérprete privado...') printf "%s" 'Downloading private interpreter...'; return;;
   'Prueba real: Qt, Tk, multimedia e identidad...') printf "%s" 'Running test: Qt, Tk, multimedia and identity...'; return;;
   'La preparación no se completó. Se conserva la instalación previa.') printf "%s" 'Preparation did not complete. The previous installation is retained.'; return;;
   'Preparando entorno privado...') printf "%s" 'Preparing private environment...'; return;;
   'No se pudo preparar DVisual Engine. Comprueba Internet, espacio libre y el registro. Se conserva la instalación previa.') printf "%s" 'Could not prepare DVisual Engine. Check Internet access, free space and the log. The previous installation is retained.'; return;;
   'La ruta existente no pertenece a DVisual Engine.') printf "%s" 'The existing path does not belong to DVisual Engine.'; return;;
   'No se pudo respaldar la instalación anterior.') printf "%s" 'Could not back up the previous installation.'; return;;
   'No se pudo completar el reemplazo. Consulta el registro.') printf "%s" 'Could not complete replacement. Check the log.'; return;;
   'D’Visual Engine — preparación inicial') printf "%s" 'D’Visual Engine — initial preparation'; return;;
   'D’Visual descargará las bibliotecas de sus proveedores originales (aprox. 580 MB). Necesitas conexión a Internet y al menos 3 GB libres. No se instalará Python global ni se enviarán tus proyectos. ¿Continuar?') printf "%s" 'D’Visual will download libraries from original providers (approx. 580 MB). You need Internet access and at least 3 GB free. No system Python will be installed and your projects will not be uploaded. Continue?'; return;;
   Registro:) printf "%s" Log:; return;;
  esac
 fi
 printf '%s' "$1"
}

hash=$(sha256sum "$base/SUITE_MANIFEST.json"|cut -c1-64)
dest="$state/0.31.1-$hash"
log="$state/setup.log"
stage=
cleanup(){ if [ -n "$stage" ] && [ -d "$stage" ]; then rm -rf -- "$stage"; fi; }
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
error(){ zenity --error --title="D’Visual Engine" --width=480 --text="$(dv_text "$1")\n$(dv_text "Registro:") $log" 2>/dev/null || true; exit 1; }
# Development-only cache: still verifies all sizes and SHA-256, never skips preflight.
cache=${DV_VERIFIED_DEPENDENCY_CACHE:-}
repair=0
if [ "${1:-}" = --repair ]; then repair=1; shift; fi
if [ "$repair" = 0 ] && [ -f "$dest/.online-ready" ] && [ -x "$dest/DVisualStudio" ]; then exec "$dest/DVisualStudio" "$@"; fi
exec 9>"$state/setup.lock"
flock -n 9 || error 'Ya hay una preparación de DVisual Engine en curso.'
if [ "$repair" = 0 ] && [ -f "$dest/.online-ready" ] && [ -x "$dest/DVisualStudio" ]; then exec 9>&-; exec "$dest/DVisualStudio" "$@"; fi
if [ -z "$cache" ]; then
 es_selected=TRUE; en_selected=FALSE
 if [ "$DV_LANGUAGE" = en ]; then es_selected=FALSE; en_selected=TRUE; fi
 chosen=$(zenity --list --radiolist --title="DVisual Engine — Idioma / Language" --text="Selecciona el idioma / Select language" --column=" " --column="Code" --column="Idioma / Language" --hide-column=2 --print-column=2 "$es_selected" es Español "$en_selected" en English) || exit 0
 case "$chosen" in es|en) DV_LANGUAGE=$chosen; export DV_LANGUAGE;; *) exit 0;; esac
 tmp_lang=$(mktemp "$state/../.language.XXXXXXXX")
 if ! (printf '%s\n' "$DV_LANGUAGE" > "$tmp_lang" && mv -f -- "$tmp_lang" "$preference"); then rm -f -- "$tmp_lang"; fi
 zenity --question --title="$(dv_text 'D’Visual Engine — preparación inicial')" --width=490 --text="$(dv_text 'D’Visual descargará las bibliotecas de sus proveedores originales (aprox. 580 MB). Necesitas conexión a Internet y al menos 3 GB libres. No se instalará Python global ni se enviarán tus proyectos. ¿Continuar?')" || exit 0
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
 printf "%s\n" "$(dv_text 'Copiando y verificando aplicación...')" > "$status"
 cp -a "$base/." "$stage/"
 # Manifest protects all app code before executing it. sha256sum syntax is produced by the package builder.
 (cd "$stage"; sha256sum --quiet -c APP_SHA256.txt)
 printf "%s\n" "$(dv_text 'Descargando intérprete privado...')" > "$status"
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
 printf "%s\n" "$(dv_text 'Prueba real: Qt, Tk, multimedia e identidad...')" > "$status"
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
  printf '# %s\n' "$(cat "$status" 2>/dev/null || dv_text 'Preparando entorno privado...')"
  sleep 1
 done
 ) | zenity --progress --pulsate --no-cancel --auto-close --title="D’Visual Engine" --width=540 --text="$(dv_text 'Preparando entorno privado...')" >/dev/null 2>&1 || true
 wait "$pid" || error 'No se pudo preparar DVisual Engine. Comprueba Internet, espacio libre y el registro. Se conserva la instalación previa.'
fi
# Install transaction: backup prior tree and restore if move fails.
backup=
if [ -e "$dest" ]; then
 if [ ! -f "$dest/.online-ready" ] || [ -L "$dest" ]; then error 'La ruta existente no pertenece a DVisual Engine.'; fi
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
