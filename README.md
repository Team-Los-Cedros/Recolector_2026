# Robot Autónomo UVM 2026 — Recolección y Clasificación de 16 Carretes

Repositorio de documentación, firmware, visión en Hailo-8, control autónomo, videos de pruebas e historial de iteraciones del robot para el **Campeonato de Robótica UVM 2026** (pista de `3 × 3 m`, diamante central blanco, 4 esquinas triangulares de color `rojo`, `verde`, `azul`, `amarillo`, borde perimetral negro de descalificación y 16 carretes — 4 por color — en un máximo de 5 minutos).

## Estado actual (verificado en pista)
- **Récord verificado**: **16/16 carretes entregados en `4 min 22 s` (`262.27 s`)** — **38 segundos por debajo del límite oficial de 5 minutos**, con parada limpia automática tras confirmar la pista vacía.
- **Historial reciente multi-bloque**: `12/12` (`100 %`) en `4 min 44 s` (`v9`), `14/16` en `4 min 55 s` (`v17`), `15/16` en `4 min 55 s` (`v19`, 15/15 confirmados por `TCS3472`, 0 salidas) y **`16/16` en `4 min 22 s`** en la corrida de validación con autoinicio.
- **Modelo de visión**: YOLOv8n entrenado con **885 imágenes** (`mAP50 = 0.960`, `mAP50-95 = 0.911`), compilado con Hailo Dataflow Compiler `3.34.0` a `objetos_v0.hef` (**317.57 FPS** en Hailo-8 26 TOPS).
- **Navegación y entrega**: Mapa angular auto-calibrable de las 4 esquinas mediante IMU (`MPU6050`) con **re-calibración continua** en cada entrega + confirmación física con sensor de piso `TCS3472` calibrado para las 6 superficies (`PISTA`, `NEGRO`, `ROJO`, `VERDE`, `AZUL`, `AMARILLO`) + escape `±16°` ante borde negro + autoexposición libre (`--sin-bloqueo-ae`) y rangos HSV calibrados para `amarillo` y `azul`.
- **Autoinicio listo para competencia**: servicio `systemd` ([uvm-robot.service](src/pi5/systemd/uvm-robot.service)) que arranca automáticamente al encender la Raspberry Pi 5 esperando el botón físico **GP21** y se rearma solo al terminar cada ronda.

---

## Videos de Iteraciones (ver en línea sin descargar)

Todos los videos están codificados en **H.264 (`yuv420p`, `+faststart`)** dentro de [`videos/`](videos/) y se pueden reproducir **directamente en el navegador sin descargar** desde la galería web de GitHub Pages:

👉 **[Abrir Galería Completa de Videos (reproducción directa)](https://team-los-cedros.github.io/Recolector_2026/)**

| Iteración | Resultado | Miniatura (clic para ver sin descargar) |
|---|---|---|
| **Hito 4 — `v19` (16 bloques)** | **15/16 en `4:55`** (15/15 TCS3472, HSV calibrado + AE libre) | [![Ver v19](videos/posters/08_hito4_16bloques_v19_15de16.jpg)](https://team-los-cedros.github.io/Recolector_2026/#v19) |
| **Hito 4 — `v17` (16 bloques)** | **14/16 en `4:55`** (14/14 TCS3472, 0 bucles, 0 salidas) | [![Ver v17](videos/posters/07_hito4_16bloques_v17_14de16.jpg)](https://team-los-cedros.github.io/Recolector_2026/#v17) |
| **Hito 4 — `v13` (16 bloques)** | **11/16 en `4:55`** (primera iteración de densidad completa) | [![Ver v13](videos/posters/06_hito4_16bloques_v13_11de16.jpg)](https://team-los-cedros.github.io/Recolector_2026/#v13) |
| **Hito 3 — Turbo v5 (4 bloques)** | **4/4** con entrega profunda confirmada por TCS3472 | [![Ver Turbo v5](videos/posters/05_hito3_turbo5_4de4.jpg)](https://team-los-cedros.github.io/Recolector_2026/#turbo5) |
| **Hito 3 — Turbo v3 (4 bloques)** | **4/4 en `1:06`** (`16.5 s/bloque`) | [![Ver Turbo v3](videos/posters/04_hito3_turbo3_4de4.jpg)](https://team-los-cedros.github.io/Recolector_2026/#turbo3) |
| **Hito 3 — Turbo v2 (4 bloques)** | **4/4 en `1:15`** (freno inmediato TCS3472) | [![Ver Turbo v2](videos/posters/03_hito3_turbo2_4de4.jpg)](https://team-los-cedros.github.io/Recolector_2026/#turbo2) |
| **Hito 3 — Turbo v1 (4 bloques)** | **4/4 en `1:28`** (bucle 50 Hz + rampa garra 4×) | [![Ver Turbo v1](videos/posters/02_hito3_turbo1_4de4.jpg)](https://team-los-cedros.github.io/Recolector_2026/#turbo1) |
| **Hito 3 — Rápida (4 bloques)** | **4/4** primera corrida fluida sin roces | [![Ver Rápida](videos/posters/01_hito3_rapida_4de4.jpg)](https://team-los-cedros.github.io/Recolector_2026/#rapida) |

---

## Estructura del repositorio

```text
UVM-2026-Robot/
├── README.md                              # Resumen del proyecto, videos y arranque rápido
├── index.html                             # Galería web HTML5 (GitHub Pages) para ver videos sin descargar
├── .gitignore
├── videos/                                # Videos H.264 +faststart de las iteraciones y miniaturas
│   ├── 01_hito3_rapida_4de4.mp4 ... 08_hito4_16bloques_v19_15de16.mp4
│   └── posters/
├── docs/
│   ├── ARQUITECTURA.md                    # Hardware, pinout, pipeline Hailo-8, TCS3472 y FSM
│   ├── ITERACIONES.md                     # Historial detallado de versiones, bugs y tiempos
│   ├── GUIA_USO.md                        # Cómo sincronizar, flashear, calibrar, autoinicio y grabar
│   └── ROADMAP_PENDIENTES.md              # Tareas pendientes, mejoras de lógica y próximos hitos
├── src/
│   ├── pi5/                               # Visión Hailo-8 + OpenCV, enlace serial, FSM, systemd y herramientas
│   │   ├── herramientas/                  # Panel web USB+Pi5 y randomizador de pista sin logos
│   │   └── systemd/uvm-robot.service      # Servicio de autoinicio al encender la Raspberry Pi 5
│   └── pico/                              # Firmware MicroPython Pico 2 (IMU, TCS3472, servos, motor)
└── cad/                                   # Diseño 3D paramétrico del carrete oficial (50x50 mm)
```

## Arranque rápido

1. **Modo competencia (autoinicio)**: al encender la Raspberry Pi 5, `uvm-robot.service` arranca solo (~10 s), hace parpadear el LED y espera la pulsación física del botón **GP21**.
   - Panel web directo de la Pi 5 (cámara + cronómetro + botón **STOP**): `http://192.168.0.115:8085/`
2. **Panel web local en Windows** (cámara USB cenital + Pi 5 + STOP en `http://127.0.0.1:8090/`):
   ```powershell
   py -u src/pi5/herramientas/panel_pruebas_usb.py --puerto 8090 --pi-host 192.168.0.115 --pi-puerto 8085
   ```
3. **Ejecución manual por SSH en la Raspberry Pi 5**:
   ```bash
   sudo systemctl stop uvm-robot.service
   cd ~/PR1/src/pi5/recoleccion_uvm
   python3 -u prueba_recoleccion_opencv.py \
     --modo recoleccion --detector hailo --entrega zona_color \
     --por-color 4 --tiempo-max 295 --sin-bloqueo-ae --grabar /home/pi/corrida.mp4
   ```

## Documentación
- [Arquitectura técnica](docs/ARQUITECTURA.md)
- [Historial de iteraciones y resultados](docs/ITERACIONES.md)
- [Guía de operación, calibración y despliegue](docs/GUIA_USO.md)
- [Tareas pendientes y mejoras de lógica](docs/ROADMAP_PENDIENTES.md)
