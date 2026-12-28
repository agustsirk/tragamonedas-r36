#!/bin/bash
# ==============================================================================
# Instalador automático 1-clic de Royal Ultra Slots 777 para R36 Ultra (ArkOS)
# Detecta /roms2/ports o /roms/ports, instala el juego y deja listo el .sh
# ==============================================================================
set -e

REPO_URL="https://github.com/agustsirk/tragamonedas-r36.git"
TAR_URL="https://github.com/agustsirk/tragamonedas-r36/archive/refs/heads/main.tar.gz"

# Detectar carpeta de Ports en ArkOS (prioriza segunda microSD si existe /roms2/ports)
if [ -d "/roms2/ports" ]; then
    PORTS_DIR="/roms2/ports"
elif [ -d "/roms/ports" ]; then
    PORTS_DIR="/roms/ports"
else
    PORTS_DIR="$HOME/ports"
    mkdir -p "$PORTS_DIR"
fi

TARGET_DIR="$PORTS_DIR/royal_ultra_slots"
TMP_CLONE="/tmp/tragamonedas_r36_install"

echo "=================================================="
echo "  Instalando Royal Ultra Slots 777 en: $PORTS_DIR"
echo "=================================================="

rm -rf "$TMP_CLONE"

if command -v git >/dev/null 2>&1; then
    echo "[1/3] Descargando repositorio desde GitHub..."
    git clone --depth 1 "$REPO_URL" "$TMP_CLONE"
else
    echo "[1/3] Descargando archivo desde GitHub (sin git)..."
    TMP_TAR="/tmp/tragamonedas_r36.tar.gz"
    rm -f "$TMP_TAR"
    curl -fSL "$TAR_URL" -o "$TMP_TAR"
    mkdir -p "$TMP_CLONE"
    tar -xzf "$TMP_TAR" -C "$TMP_CLONE" --strip-components=1
    rm -f "$TMP_TAR"
fi

# Preservar state.json y hotspot.conf si ya existía una instalación previa
SAVED_STATE="/tmp/royal_ultra_state_backup.json"
SAVED_CONF="/tmp/royal_ultra_conf_backup.conf"
rm -f "$SAVED_STATE" "$SAVED_CONF"
[ -f "$TARGET_DIR/state.json" ] && cp "$TARGET_DIR/state.json" "$SAVED_STATE"
[ -f "$TARGET_DIR/hotspot.conf" ] && cp "$TARGET_DIR/hotspot.conf" "$SAVED_CONF"

echo "[2/3] Instalando archivos y lanzador Royal_Ultra_Slots.sh..."
rm -rf "$TARGET_DIR"
cp -r "$TMP_CLONE/royal_ultra_slots" "$TARGET_DIR"
cp "$TMP_CLONE/Royal_Ultra_Slots.sh" "$PORTS_DIR/Royal_Ultra_Slots.sh"
rm -rf "$TMP_CLONE"

[ -f "$SAVED_STATE" ] && mv "$SAVED_STATE" "$TARGET_DIR/state.json"
[ -f "$SAVED_CONF" ] && mv "$SAVED_CONF" "$TARGET_DIR/hotspot.conf"

chmod +x "$PORTS_DIR/Royal_Ultra_Slots.sh" "$TARGET_DIR/hotspot.sh" "$TARGET_DIR/main.py"

echo "[3/3] Verificando Python3 y libSDL2 nativo..."
if python3 -c "import ctypes; ctypes.CDLL('libSDL2-2.0.so.0')" 2>/dev/null; then
    echo "OK: Python3 + libSDL2 listos (no se requiere instalar nada más)."
else
    echo "AVISO: No se detectó libSDL2-2.0.so.0. En ArkOS suele venir preinstalada; si falta usa: sudo apt update && sudo apt install -y libsdl2-2.0-0"
fi

echo ""
echo "¡LISTO! Royal Ultra Slots 777 instalado en $PORTS_DIR"
echo "1) Entra en tu R36 Ultra a: Ports -> Royal_Ultra_Slots"
echo "2) Pulsa [SELECT] en la consola para ver los códigos QR del Hotspot (R36-SLOTS / 77777777)"
echo "3) Conecta tu celular y abre http://10.42.0.1:8080 para el Mando + Panel Maestro"
