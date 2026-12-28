#!/bin/bash
# ==============================================================================
# Lanzador de 'Royal Ultra Slots 777' para ArkOS / ArkOS4Clone / R36 Ultra (720x720)
# Incluye Hotspot Wi-Fi automático (R36-SLOTS) y soporte KMSDRM nativo + fallback.
# ==============================================================================

XDG_DATA_HOME=${XDG_DATA_HOME:-$HOME/.local/share}

# Cargar PortMaster control.txt si existe (para mapeo de controles del mando)
controlfolder=""
for p in "/opt/system/Tools/PortMaster" "/opt/tools/PortMaster" "$XDG_DATA_HOME/PortMaster" "/roms2/ports/PortMaster" "/roms/ports/PortMaster"; do
    if [ -f "$p/control.txt" ]; then
        controlfolder="$p"
        break
    fi
done

if [ -n "$controlfolder" ]; then
    # shellcheck disable=SC1091
    source "$controlfolder/control.txt"
    [ -f "${controlfolder}/mod_${CFW_NAME}.txt" ] && source "${controlfolder}/mod_${CFW_NAME}.txt"
    get_controls
fi

SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"
if [ -d "$SCRIPT_DIR/royal_ultra_slots" ]; then
    GAMEDIR="$SCRIPT_DIR/royal_ultra_slots"
else
    GAMEDIR="$SCRIPT_DIR"
fi

cd "$GAMEDIR" || exit 1

# Cargar configuración del Hotspot y puerto web
WEB_PORT=8080
[ -f "$GAMEDIR/hotspot.conf" ] && source "$GAMEDIR/hotspot.conf"

chmod +x "$GAMEDIR/hotspot.sh" "$GAMEDIR/main.py" 2>/dev/null || true

# Permisos para video DRM/KMS, framebuffer y consola tty1 en ArkOS
sudo chmod 666 /dev/dri/* /dev/fb0 /dev/tty1 2>/dev/null || chmod 666 /dev/dri/* /dev/fb0 /dev/tty1 2>/dev/null || true

cleanup() {
    echo "[Royal Ultra] Cerrando y restaurando Wi-Fi..." >> "$GAMEDIR/log.txt"
    bash "$GAMEDIR/hotspot.sh" stop >> "$GAMEDIR/log.txt" 2>&1 || true
    if declare -F pm_finish >/dev/null 2>&1; then
        pm_finish
    else
        sudo systemctl restart oga_events >/dev/null 2>&1 &
    fi
}
trap cleanup EXIT

# Iniciar Hotspot Wi-Fi propio de la R36 Ultra (con fallback automático a Wi-Fi)
echo "[Royal Ultra] Iniciando Hotspot / red..." > "$GAMEDIR/log.txt"
bash "$GAMEDIR/hotspot.sh" start >> "$GAMEDIR/log.txt" 2>&1 || true

# Exportar configuración de controles y video SDL2 para R36 Ultra
export SDL_GAMECONTROLLERCONFIG="${sdl_controllerconfig:-$SDL_GAMECONTROLLERCONFIG}"
export SDL_VIDEODRIVER=kmsdrm
export SDL_VIDEO_CENTERED=1
export XDG_RUNTIME_DIR="/tmp/runtime-ark"
mkdir -p "$XDG_RUNTIME_DIR" 2>/dev/null || true

if declare -F pm_platform_helper >/dev/null 2>&1; then
    pm_platform_helper "$(command -v python3)"
fi

clear > /dev/tty1 2>/dev/null || true
python3 "$GAMEDIR/main.py" --fullscreen --port "$WEB_PORT" --hotspot-script "$GAMEDIR/hotspot.sh" >> "$GAMEDIR/log.txt" 2>&1
RC=$?

# Fallback automático si SDL_VIDEODRIVER=kmsdrm falla en alguna revisión de ArkOS
if [ "$RC" -ne 0 ]; then
    echo "--- Reintentando sin SDL_VIDEODRIVER forzado (rc=$RC) ---" >> "$GAMEDIR/log.txt"
    unset SDL_VIDEODRIVER
    python3 "$GAMEDIR/main.py" --fullscreen --port "$WEB_PORT" --hotspot-script "$GAMEDIR/hotspot.sh" >> "$GAMEDIR/log.txt" 2>&1
fi
