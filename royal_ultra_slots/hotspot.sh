#!/bin/bash
# Royal Ultra Slots — Hotspot Wi-Fi Manager para ArkOS / ArkOS4Clone (R36 Ultra)
# Crea un punto de acceso (AP) offline para conectar el teléfono en cualquier lugar,
# y restaura el Wi-Fi anterior automáticamente al salir del juego.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONF_FILE="$SCRIPT_DIR/hotspot.conf"
NETINFO_FILE="$SCRIPT_DIR/.netinfo"
PREV_WIFI_FILE="$SCRIPT_DIR/.prev_wifi"
AP_CONN_NAME="R36-SLOTS-AP"

# Defaults
START_MODE="hotspot"
HOTSPOT_SSID="R36-SLOTS"
HOTSPOT_PASS="77777777"
WEB_PORT="8080"

if [ -f "$CONF_FILE" ]; then
    # shellcheck disable=SC1090
    source "$CONF_FILE"
fi

# Detect sudo helper (ArkOS sets ESUDO=sudo or runs as root)
if [ "$(id -u)" -eq 0 ]; then
    SUDO=""
elif command -v sudo >/dev/null 2>&1; then
    SUDO="sudo"
else
    SUDO=""
fi

detect_wifi_iface() {
    local dev=""
    if command -v nmcli >/dev/null 2>&1; then
        dev=$(nmcli -t -f DEVICE,TYPE dev status 2>/dev/null | awk -F: '$2=="wifi"{print $1; exit}')
    fi
    if [ -z "$dev" ] && command -v iw >/dev/null 2>&1; then
        dev=$(iw dev 2>/dev/null | awk '$1=="Interface"{print $2; exit}')
    fi
    if [ -z "$dev" ]; then
        for d in /sys/class/net/*; do
            if [ -d "$d/wireless" ]; then
                dev="$(basename "$d")"
                break
            fi
        done
    fi
    echo "${dev:-wlan0}"
}

get_iface_ip() {
    local iface="$1"
    ip -4 -o addr show dev "$iface" 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -n1
}

get_any_ip() {
    ip -4 -o addr show 2>/dev/null | awk '!/127\.0\.0\.1/{print $4}' | cut -d/ -f1 | head -n1
}

write_netinfo() {
    local mode="$1" ssid="$2" pass="$3" ip="$4" status="$5"
    cat > "$NETINFO_FILE" <<EOF
MODE=$mode
SSID=$ssid
PASSWORD=$pass
IP=$ip
STATUS=$status
EOF
}

save_previous_wifi() {
    if command -v nmcli >/dev/null 2>&1 && [ ! -f "$PREV_WIFI_FILE" ]; then
        local active
        active=$(nmcli -t -f NAME,TYPE,STATE con show --active 2>/dev/null | awk -F: '$2=="802-11-wireless" && $1!="'"$AP_CONN_NAME"'"{print $1; exit}')
        if [ -n "$active" ]; then
            echo "$active" > "$PREV_WIFI_FILE"
        fi
    fi
}

stop_hotspot() {
    if command -v nmcli >/dev/null 2>&1; then
        $SUDO nmcli con down "$AP_CONN_NAME" >/dev/null 2>&1 || true
        $SUDO nmcli con delete "$AP_CONN_NAME" >/dev/null 2>&1 || true
    fi
    # Kill fallback hostapd/dnsmasq if used
    if [ -f "$SCRIPT_DIR/.hostapd.pid" ]; then
        $SUDO kill "$(cat "$SCRIPT_DIR/.hostapd.pid")" 2>/dev/null || true
        rm -f "$SCRIPT_DIR/.hostapd.pid"
    fi
    if [ -f "$SCRIPT_DIR/.dnsmasq.pid" ]; then
        $SUDO kill "$(cat "$SCRIPT_DIR/.dnsmasq.pid")" 2>/dev/null || true
        rm -f "$SCRIPT_DIR/.dnsmasq.pid"
    fi
    # Restore previous Wi-Fi connection if we saved one
    if [ -f "$PREV_WIFI_FILE" ]; then
        local prev
        prev="$(cat "$PREV_WIFI_FILE")"
        rm -f "$PREV_WIFI_FILE"
        if [ -n "$prev" ] && command -v nmcli >/dev/null 2>&1; then
            $SUDO nmcli con up "$prev" >/dev/null 2>&1 || true
        fi
    fi
}

start_wifi_mode() {
    stop_hotspot
    sleep 1
    local iface ip ssid
    iface="$(detect_wifi_iface)"
    ip="$(get_iface_ip "$iface")"
    [ -z "$ip" ] && ip="$(get_any_ip)"
    ssid=""
    if command -v nmcli >/dev/null 2>&1; then
        ssid=$(nmcli -t -f ACTIVE,SSID dev wifi 2>/dev/null | awk -F: '$1=="yes"{print $2; exit}')
    fi
    if [ -n "$ip" ]; then
        write_netinfo "wifi" "$ssid" "" "$ip" "Wi-Fi conectado"
    else
        write_netinfo "wifi" "" "" "127.0.0.1" "Sin conexión Wi-Fi"
    fi
}

start_hotspot() {
    local iface
    iface="$(detect_wifi_iface)"
    save_previous_wifi

    # Ensure Wi-Fi radio is enabled & unblocked
    command -v rfkill >/dev/null 2>&1 && $SUDO rfkill unblock wifi >/dev/null 2>&1 || true

    if command -v nmcli >/dev/null 2>&1; then
        $SUDO nmcli radio wifi on >/dev/null 2>&1 || true
        $SUDO nmcli con delete "$AP_CONN_NAME" >/dev/null 2>&1 || true

        # Method 1: Explicit NetworkManager AP profile (shared IPv4 = auto DHCP at 10.42.0.1)
        if $SUDO nmcli con add type wifi ifname "$iface" con-name "$AP_CONN_NAME" autoconnect no ssid "$HOTSPOT_SSID" >/dev/null 2>&1 \
           && $SUDO nmcli con modify "$AP_CONN_NAME" \
                802-11-wireless.mode ap \
                802-11-wireless.band bg \
                ipv4.method shared \
                ipv4.addresses 10.42.0.1/24 \
                wifi-sec.key-mgmt wpa-psk \
                wifi-sec.psk "$HOTSPOT_PASS" >/dev/null 2>&1 \
           && $SUDO nmcli con up "$AP_CONN_NAME" >/dev/null 2>&1; then
            sleep 1
            local ip
            ip="$(get_iface_ip "$iface")"
            write_netinfo "hotspot" "$HOTSPOT_SSID" "$HOTSPOT_PASS" "${ip:-10.42.0.1}" "Hotspot activo"
            return 0
        fi

        # Method 2: nmcli dev wifi hotspot shorthand
        $SUDO nmcli con delete "$AP_CONN_NAME" >/dev/null 2>&1 || true
        if $SUDO nmcli dev wifi hotspot ifname "$iface" con-name "$AP_CONN_NAME" ssid "$HOTSPOT_SSID" password "$HOTSPOT_PASS" >/dev/null 2>&1; then
            sleep 1
            local ip
            ip="$(get_iface_ip "$iface")"
            write_netinfo "hotspot" "$HOTSPOT_SSID" "$HOTSPOT_PASS" "${ip:-10.42.0.1}" "Hotspot activo"
            return 0
        fi
    fi

    # Method 3: hostapd + dnsmasq fallback (if installed and nmcli unavailable/failed)
    if command -v hostapd >/dev/null 2>&1 && command -v dnsmasq >/dev/null 2>&1; then
        cat > "$SCRIPT_DIR/.hostapd.conf" <<EOF
interface=$iface
driver=nl80211
ssid=$HOTSPOT_SSID
hw_mode=g
channel=6
wmm_enabled=0
auth_algs=1
wpa=2
wpa_passphrase=$HOTSPOT_PASS
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
EOF
        $SUDO ip link set "$iface" up >/dev/null 2>&1 || true
        $SUDO ip addr flush dev "$iface" >/dev/null 2>&1 || true
        $SUDO ip addr add 10.42.0.1/24 dev "$iface" >/dev/null 2>&1 || true
        $SUDO hostapd -B -P "$SCRIPT_DIR/.hostapd.pid" "$SCRIPT_DIR/.hostapd.conf" >/dev/null 2>&1 && {
            $SUDO dnsmasq --interface="$iface" --bind-interfaces \
                --dhcp-range=10.42.0.10,10.42.0.50,12h \
                --address=/#/10.42.0.1 \
                --pid-file="$SCRIPT_DIR/.dnsmasq.pid" >/dev/null 2>&1 || true
            write_netinfo "hotspot" "$HOTSPOT_SSID" "$HOTSPOT_PASS" "10.42.0.1" "Hotspot activo"
            return 0
        }
    fi

    # Graceful fallback: chip/driver does not support AP mode -> keep existing Wi-Fi
    stop_hotspot
    local cur_ip
    cur_ip="$(get_iface_ip "$iface")"
    [ -z "$cur_ip" ] && cur_ip="$(get_any_ip)"
    if [ -n "$cur_ip" ]; then
        write_netinfo "wifi" "" "" "$cur_ip" "Chip sin modo AP · Usando Wi-Fi"
    else
        write_netinfo "wifi" "" "" "127.0.0.1" "AP no soportado · Conecta a Wi-Fi"
    fi
    return 1
}

case "${1:-start}" in
    start)
        if [ "$START_MODE" = "wifi" ]; then
            start_wifi_mode
        elif [ "$START_MODE" = "auto" ]; then
            # Si ya hay una IP Wi-Fi activa, consérvala para que todas las R36 se vean entre sí
            iface="$(detect_wifi_iface)"
            cur_ip="$(get_iface_ip "$iface")"
            [ -z "$cur_ip" ] && cur_ip="$(get_any_ip)"
            if [ -n "$cur_ip" ] && [ "$cur_ip" != "127.0.0.1" ]; then
                ssid=""
                if command -v nmcli >/dev/null 2>&1; then
                    ssid=$(nmcli -t -f ACTIVE,SSID dev wifi 2>/dev/null | awk -F: '$1=="yes"{print $2; exit}')
                fi
                write_netinfo "wifi" "$ssid" "" "$cur_ip" "Wi-Fi multi-consola"
            else
                start_hotspot
            fi
        else
            start_hotspot
        fi
        ;;
    wifi)
        start_wifi_mode
        ;;
    stop)
        stop_hotspot
        rm -f "$NETINFO_FILE"
        ;;
    *)
        echo "Uso: $0 {start|wifi|stop}"
        exit 1
        ;;
esac
