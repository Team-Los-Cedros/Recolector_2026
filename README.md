# Robot Autónomo UVM 2026 — Recolección y Clasificación de 16 Carretes

Repositorio de documentación, firmware, visión en Hailo-8, control autónomo e historial de iteraciones del robot para el **Campeonato de Robótica UVM 2026** (pista de `3 × 3 m`, diamante central blanco, 4 esquinas triangulares de color `rojo`, `verde`, `azul`, `amarillo`, borde perimetral negro de descalificación y 16 carretes — 4 por color — en un máximo de 5 minutos).

## Estado actual (verificado en pista)
- **Modelo de visión**: YOLOv8n entrenado con **885 imágenes** (`mAP50 = 0.960`, `mAP50-95 = 0.911`), compilado con Hailo Dataflow Compiler `3.34.0` a `objetos_v0.hef` (**317.57 FPS** en Hailo-8 26 TOPS).
- **Agarre y confirmación**: 4/4 agarres a la primera sin falsos positivos (`VERIFICAR_AGARRE` con retroceso en giro hacia la zona destino).
- **Navegación y entrega**: Mapa auto-calibrable de las 4 esquinas mediante IMU (`MPU6050`) desde cualquier esquina o borde de arranque + confirmación física dentro de la zona con sensor de piso `TCS3472` calibrado para las 6 superficies (`BLANCO`, `NEGRO`, `ROJO`, `VERDE`, `AZUL`, `AMARILLO`) + doble protección contra la línea negra perimetral.
- **Mejor tiempo registrado (4 bloques)**: **66 segundos (`16.5 s/bloque`)** — proyección de `~4 min 20 s` para los 16 bloques (por debajo del límite de 5 minutos).

## Estructura del repositorio

```text
UVM-2026-Robot/
├── README.md                  # Resumen del proyecto y arranque rápido
├── .gitignore
├── docs/
│   ├── ARQUITECTURA.md        # Hardware, pinout, pipeline Hailo-8, TCS3472 y FSM
│   ├── ITERACIONES.md         # Historial detallado de versiones, bugs y tiempos
│   ├── GUIA_USO.md            # Cómo sincronizar, flashear, calibrar, correr y grabar
│   └── ROADMAP_PENDIENTES.md  # Tareas pendientes, mejoras de lógica y próximos hitos
├── src/
│   ├── pi5/                   # Visión Hailo-8 + OpenCV, enlace serial, FSM y panel STOP
│   └── pico/                  # Firmware MicroPython Pico 2 (IMU, TCS3472, servos, motor)
└── cad/                       # Diseño 3D paramétrico del carrete oficial (50x50 mm)
```

## Arranque rápido en la Raspberry Pi 5

```bash
cd ~/PR1/src/pi5/recoleccion_uvm

# 1. Prueba de 4 bloques (1 por color) con arranque automático y grabación MP4
python3 -u prueba_recoleccion_opencv.py \
  --modo recoleccion --detector hailo --entrega zona_color \
  --por-color 1 --auto --grabar /tmp/corrida.mp4

# 2. Ronda completa de competencia (16 bloques = 4 por color, esperando botón GP21)
python3 -u prueba_recoleccion_opencv.py \
  --modo recoleccion --detector hailo --entrega zona_color --por-color 4
```

- Stream en vivo y botón **STOP** de emergencia: `http://192.168.0.115:8085/` (y panel local con webcam USB en `http://127.0.0.1:8090/`).

## Documentación
- [Arquitectura técnica](docs/ARQUITECTURA.md)
- [Historial de iteraciones y resultados](docs/ITERACIONES.md)
- [Guía de operación, calibración y despliegue](docs/GUIA_USO.md)
- [Tareas pendientes y mejoras de lógica](docs/ROADMAP_PENDIENTES.md)
