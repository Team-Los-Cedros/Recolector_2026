# Arquitectura Técnica del Robot UVM 2026

## 1. Hardware y Pinout

| Subsistema | Componente | Conexión / Pinout | Notas clave |
|---|---|---|---|
| Cómputo + IA | Raspberry Pi 5 + Hailo-8 AI HAT+ (26 TOPS) | PCIe + USB `/dev/ttyACM0` (115200 baud) | Inferencia YOLOv8n en ~17.3 ms/frame |
| Cámara | Picamera2 IMX708 (gran angular 100% sensor) | CSI (`2304x1296 -> 640x360 RGB888`) | **Abrir cámara ANTES de `VDevice` Hailo** |
| Microcontrolador | Raspberry Pi Pico 2 (MicroPython) | USB serial a Pi 5 | Bucle de control ~5 ms + watchdog `500 ms` |
| Dirección | Servo delantero (Ackermann) | `GP12` (50 Hz) | `CENTRO=90`, `LIMITE_DER=70`, `LIMITE_IZQ=112` |
| Tracción | Driver TB6612FNG + motor DC | `PWMB=GP22`, `BIN1=GP27`, `BIN2=GP26`, `STBY=GP28` | PWM 2 kHz, consigna `-100..100` |
| Garra horizontal | 2 servos en espejo (dedos horizontales) | `GP10` (izq), `GP11` (der) | `90°` cerrada (`10 mm`), `112°` abierta (`80 mm`), rampa `2°/12 ms` |
| IMU | MPU6050 (`0x68`) | I2C0: `SDA=GP16`, `SCL=GP17` (400 kHz) | `+yaw` = giro izquierda (CCW), `-yaw` = derecha (CW) |
| Sensor de piso | TCS3472 (`0x29`) | I2C1: `SDA=GP18`, `SCL=GP19` (100 kHz) | Promedio móvil RGBC (4 muestras), calibrado a 6 superficies |
| Inicio físico | Botón pulsador en Pi 5 | `GP21` (pull-up) | Opcional con `--auto` para pruebas |

## 2. Pipeline de Visión (Hailo-8 + OpenCV)

1. **Captura (`vision_opencv.py`)**: `Picamera2` entrega `RGB888` en orden **BGR** en memoria a `640x360` desde el sensor completo `2304x1296` (sin recorte digital).
   > **Regla crítica**: `abrir_camara()` debe ejecutarse **antes** de inicializar `DetectorHailo` (`VDevice`/`InferVStreams`); de lo contrario `cam.capture_array()` queda bloqueado en `futex_do_wait`.
2. **Detección de carretes (`vision_hailo.py`)**:
   - Convierte `BGR -> RGB` y aplica letterbox `640x640` `uint8` (sin dividir entre 255; la normalización está embebida en el `.hef`).
   - Contrato de clases del `.hef`: `0: amarillo, 1: verde, 2: rojo, 3: azul`.
   - Umbral de confianza `--conf 0.55`, NMS `IoU > 0.45` y filtro geométrico fuera de la boca central (`0.38 <= w/h <= 1.55` y `area <= 16000`) para no leer zonas del suelo como carretes.
3. **Detección de zonas y borde negro (`vision_opencv.py`)**:
   - `detectar_zonas`: trabaja debajo del horizonte (`y >= 108`, `bottom_y >= 126`), exige densidad `area / (w*h) >= 0.28`, excluye carretes detectados por Hailo y acepta triángulos cortados por los bordes izquierdo/derecho.
   - `borde_negro_cerca`: vigila la banda frontal `y = 275..330` (excluyendo la sombra central de la garra) durante `ENTREGAR` para frenar antes de pisar la línea negra exterior.

## 3. Calibración del Sensor de Piso TCS3472

Valores reales medidos sobre el tapete UVM (`ATIME=0xF6`, `GAIN=16x`):

| Superficie | `C` | `R` | `G` | `B` | `H (°)` | `S` | Orden de evaluación en `main.py` |
|---|---|---|---|---|---|---|---|
| **AZUL** | `1491` | `385` | `577` | `616` | `190.3` | `0.376` | 1.° (`155 <= H <= 265`, `S >= 0.30`, `B >= 1.15*R`) |
| **NEGRO** | `1429` | `511` | `516` | `357` | `62.0` | `0.308` | 2.° (`C < 2600` y `S < 0.45`) |
| **BLANCO** (`PISTA`) | `10240` | `6910` | `7948` | `5892` | `90.3` | `0.259` | 3.° (`S < 0.36`) |
| **ROJO** | `4507` | `2812` | `1001` | `811` | `5.7` | `0.712` | 4.° (`H <= 28` o `H >= 330`, `S >= 0.45`) |
| **AMARILLO** | `10240` | `9361` | `9639` | `3117` | `62.6` | `0.677` | 5.° (`35 <= H <= 85`, `S >= 0.45`, `C >= 3000`) |
| **VERDE** | `6582` | `1254` | `3764` | `1208` | `118.9` | `0.679` | 6.° (`95 <= H <= 155`, `S >= 0.42`) |

> `calibrar_suelo_inicial()` solo actualiza la referencia blanca si el robot arranca sobre blanco (`C > 7000` y `S < 0.32`), permitiendo arrancar desde cualquier esquina de color.

## 4. Mapa de Esquinas Auto-calibrable y Máquina de Estados (FSM)

Orden cíclico fijo del tapete oficial UVM (`+yaw` = izquierda CCW):
`ROJO (+45°)` -> `VERDE (+135°)` -> `AMARILLO (-135°)` -> `AZUL (-45°)`.

Al detectar la primera esquina en cámara (`area >= 1800`), se calcula `offset_mapa_yaw = wrap_180((yaw - z.rumbo_deg) - RUMBO_ZONAS[z.color])`, fijando el rumbo exacto de las 4 esquinas desde cualquier posición u orientación de arranque.

```mermaid
flowchart TD
    BUSCAR["BUSCAR (prioriza carrete cercano y centrado)"] --> APROXIMAR
    APROXIMAR["APROXIMAR (embudo proporcional)"] -->|fuera de embudo| REENCARAR
    REENCARAR --> APROXIMAR
    APROXIMAR -->|en puerta y>=328| ABRIR["ABRIR_GARRA"]
    ABRIR --> ENTRAR["ENTRAR_EN_GARRA (asentar 0.42s)"]
    ENTRAR --> CERRAR["CERRAR_GARRA"]
    CERRAR --> VERIF["VERIFICAR_AGARRE (retroceso girando a zona)"]
    VERIF -->|en_garra=False| APROXIMAR
    VERIF -->|en_garra=True| BUSCAR_ZONA["ENTREGAR: BUSCAR_ZONA (pivote IMU izq/der)"]
    BUSCAR_ZONA --> APROX_ZONA["ENTREGAR: APROX_ZONA (crucero 95->56)"]
    APROX_ZONA --> EMPUJAR["ENTREGAR: EMPUJAR_ZONA (espera TCS3472 / borde negro)"]
    EMPUJAR -->|piso=color o borde negro| SOLTAR["ENTREGAR: SOLTAR"]
    SOLTAR -->|quedan bloques| VOLVER["VOLVER_CENTRO (rumbo opuesto IMU)"]
    VOLVER --> BUSCAR
    SOLTAR -->|0 pendientes| FIN["FIN"]
```
