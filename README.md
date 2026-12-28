# 🎰 Royal Ultra Slots 777 — R36 Ultra + Control por Teléfono

Tragamonedas moderna de **5 rodillos × 3 filas y 20 líneas de pago**, diseñada específicamente para la pantalla cuadrada **720×720** de la **R36 Ultra** con **ArkOS / ArkOS4Clone y PortMaster**, controlada en tiempo real desde tu celular mediante **Hotspot Wi-Fi propio** (sin necesidad de internet ni instalar apps).

---

## ✨ Características Principales

- **Sin dependencias externas en la consola**: usa únicamente `python3` estándar + `libSDL2` ya presentes en ArkOS/PortMaster (no requiere `pip install` ni internet).
- **Motor moderno 5×3 / 20 líneas**:
  - 10 símbolos HD diseñados a medida (`777`, `WILD`, `SCATTER/BONUS`, `Diamante`, `Corona`, `Campana`, `BAR`, `Herradura`, `Trébol`, `Cerezas`).
  - Animación fluida a 60 FPS con rebote elástico, modo suspenso (anticipación), lluvia de monedas y efectos de sonido sintetizados de casino.
  - Bote **Grand Jackpot progresivo** y ronda de **Giros Gratis (×2 / ×3)** con 3+ símbolos Bonus.
- **Hotspot Wi-Fi automático (`R36-SLOTS`)**:
  - Al abrir el juego, la R36 Ultra crea su propia red Wi-Fi (`R36-SLOTS` / clave `77777777`) y muestra **dos códigos QR escaneables** al pulsar `SELECT` (uno para conectar al Wi-Fi y otro para abrir el panel de control).
  - Al salir (`START + SELECT`), apaga el Hotspot y reconecta automáticamente tu Wi-Fi anterior.
  - Si tu chip Wi-Fi específico no soporta modo AP, cae automáticamente a tu red Wi-Fi conectada (o al Hotspot de tu teléfono) sin bloquearse.
- **App Web Móvil (Mando Remoto + Panel Maestro)**:
  - **🎮 Mando Remoto**: espejo en vivo de los rodillos 5×3, botón grande de girar (con vibración háptica), apuesta, líneas, Max Bet, Auto-Spin y volumen.
  - **🎩 Panel Maestro (control secreto)**:
    - **Programar próximo giro / Cola de giros**: Perder, Casi-Jackpot (susto), Premio Chico, Big Win, Mega Win, **GRAND JACKPOT (5× 777)** o Giros Gratis.
    - **Control de Suerte / RTP en vivo (10%–180%)**: desde modo "Casa" hasta "Lluvia de premios".
    - **Créditos y Jackpot**: sumar/restar o fijar saldo y bote exacto al instante.
    - **Control de la consola**: bloquear/desbloquear botones físicos, enviar mensajes/banners personalizados a la pantalla, disparar lluvia de monedas y mostrar/ocultar el QR.
    - **PIN de seguridad opcional** para proteger el Panel Maestro.

---

## 📦 Instalación en tu R36 Ultra (1 comando desde Termux / SSH)

Conecta tu R36 Ultra al Wi-Fi, entra por SSH desde **Termux** (`ssh ark@<IP_DE_TU_R36>`, contraseña `ark`) y ejecuta:

```bash
curl -fsSL https://raw.githubusercontent.com/agustsirk/tragamonedas-r36/main/instalar_r36ultra.sh | bash
```

El instalador detecta automáticamente `/roms2/ports` o `/roms/ports`, descarga el juego, conserva tu configuración/saldo si ya lo tenías instalado y deja listo `Royal_Ultra_Slots.sh` en **Ports → Royal_Ultra_Slots**.

### Opción alternativa — Copia manual en microSD
Copia `Royal_Ultra_Slots.sh` y la carpeta `royal_ultra_slots/` dentro de `EASYROMS/ports/`.

---

## 📱 Cómo conectar tu teléfono

1. Abre **Royal Ultra Slots** en tu R36 Ultra.
2. Pulsa **`SELECT`** en la consola para mostrar la pantalla de **Conexión y Códigos QR**.
3. Escanea el **QR izquierdo** con la cámara de tu teléfono para conectarte a la red Wi-Fi **`R36-SLOTS`** (clave: `77777777`).
   - *Tip*: si tu teléfono pregunta *"Esta red no tiene internet, ¿permanecer conectado?"*, elige **Mantener conexión / Conectar solo esta vez**.
4. Escanea el **QR derecho** (o abre tu navegador en `http://10.42.0.1:8080`).
5. Pulsa **`SELECT`** o **`B`** en la consola para ocultar el QR y dejar la tragamonedas limpia en pantalla.

> **Cambiar entre Hotspot R36 y tu Wi-Fi actual**: dentro de la pantalla QR (`SELECT`), pulsa **`X`**, o edita `hotspot.conf` (`START_MODE=wifi`).

---

## 🎮 Controles Físicos en la R36 Ultra

| Botón | Acción |
|---|---|
| **`A`** / **`START`** | Girar rodillos / Parada rápida / Saltar celebración |
| **`D-Pad ◄ / ►`** | Bajar / Subir apuesta por línea |
| **`D-Pad ▲ / ▼`** | Subir / Bajar líneas activas (1 / 5 / 10 / 15 / 20) |
| **`X`** | Activar / Desactivar Auto-Spin *(o cambiar Hotspot/Wi-Fi en menú QR)* |
| **`Y`** | Abrir / Cerrar Tabla de Pagos |
| **`R1`** | Apuesta Máxima (Max Bet) |
| **`L1`** | Silenciar / Activar sonido |
| **`B`** | Cerrar menú / Detener Auto-Spin |
| **`SELECT`** | Mostrar / Ocultar códigos QR e información de conexión |
| **`START + SELECT`** | Salir del juego y restaurar Wi-Fi |

---

## 💻 Probarlo en PC (Linux)
```bash
cd royal_ultra_slots
python3 main.py
```
Luego abre `http://localhost:8080` en tu navegador (o la IP local de tu PC desde tu teléfono).
