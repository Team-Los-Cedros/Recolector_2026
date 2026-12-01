# Historial de Iteraciones y Resultados

Registro cronológico de los hitos, problemas detectados en pruebas reales, soluciones aplicadas y evolución de tiempos.

## Evolución de tiempos (4 bloques — 1 por color)

| Iteración | Perfil / Cambios clave | Tiempo (4 bloques) | Promedio / bloque | Proyección 16 bloques | Resultado |
|---|---|---:|---:|---:|---|
| **Hito 1** | Detección Hailo-8 + agarre + `soltar_en_sitio` | — | — | — | Agarre confirmado en boca (`cx=333, by=360`) |
| **Hito 2 v1–v3** | Zona por cámara + TCS3472 calibrado + mapa IMU | `~3 min 45 s` | `~56 s` | `~15 min` | **4/4** confirmados (`AZUL`, `AMARILLO`, `ROJO`, `VERDE`) |
| **Hito 3 — Rápida** | `vel_aprox=30`, `vel_entrega=34`, `LIMITE_IZQ=112` | `~2 min 10 s` | `~32 s` | `~8 min 30 s` | **4/4** confirmados por TCS3472, 0 roces |
| **Hito 3 — Turbo v1** | Rampa garra `2°/12 ms`, crucero `58–60%`, bucle ~50 Hz, verificación en giro | `~1 min 28 s` | `~22 s` | `~5 min 50 s` | **4/4** agarres a la primera |
| **Hito 3 — Turbo v2** | `vel_aprox=74`, `vel_entrega=78`, pivotes `±58`, freno inmediato en TCS3472 | `~1 min 15 s` | `~19 s` | `~5 min 00 s` | **4/4** dos corridas seguidas (`1:15` y `1:18` arrancando a `-92.3°`) |
| **Hito 3 — Turbo v3** | `vel_aprox=90`, `vel_entrega=95`, pivotes `±70`, `t_asentar=0.42 s`, `negro_cam` solo en `ENTREGAR` | **`1 min 06 s`** | **`16.5 s`** | **`~4 min 20 s`** | **4/4** a la primera, 0 salidas de línea negra |
| **Hito 4 — Competencia v4–v20** | Re-calibración continua `offset_mapa_yaw` (`TCS3472`), entrega profunda (`+0.24/0.12/0.06 s`), filtro azul/negro, anti-obstrucción, intruso en garra, escape `±16°` + centrado `≤55 px`, calibración HSV `amarillo`/`azul` + `--sin-bloqueo-ae`, cronómetro web/MP4, `GP21` + autoinicio `systemd` | **`1 min 07 s`** (`4/4`) / **`49.0 s`** (`3/3`) | **`15.9–16.4 s`** | **`12/12`** (`4:44`) / **`15/16`** (`4:55`) / **`16/16` (`4:22`, récord)** | **`16/16`** en `262.27 s` (`4 min 22 s`), parada limpia automática, 0 salidas |

---

## Detalle por fase

### Fase 0 — Visión y Modelo YOLOv8n -> Hailo-8 (`.hef`)
- **Dataset combinado**: `885` imágenes (`656 train / 157 valid / 72 test`) fusionando dataset base (`547`), tanda previa (`134`) y nueva captura limpiada con verificación HSV + NMS de contención (`204` fotos).
- **Entrenamiento (Colab T4, 120 épocas, `640x640`)**: `mAP50 = 0.960`, `mAP50-95 = 0.911` (`amarillo 0.964`, `verde 0.967`, `rojo 0.933`, `azul 0.977`).
- **Compilación Hailo-8**: Hailo Dataflow Compiler `3.34.0` en WSL Ubuntu-24.04 -> `objetos_v0.hef` (`4.39 MB`, calibrado con 256 imágenes reales) -> **317.57 FPS** en Pi 5.
- **Bugs resueltos**:
  - Bloqueo de `Picamera2` (`futex_do_wait`) cuando `VDevice` se inicializaba antes -> resuelto abriendo `abrir_camara()` antes de `DetectorHailo`.
  - Cajas duplicadas sobre un mismo carrete -> resuelto con NMS `IoU > 0.45` en `vision_hailo.py`.
  - Contrato de clases Roboflow (alfabético) vs robot -> remapeado a `0: amarillo, 1: verde, 2: rojo, 3: azul`.

### Fase 1 — Hito 1 (Agarre confiable sin falsos positivos)
- **Problema inicial**: en las primeras pruebas con `vel_ciego=17`, `t_asentar=0.65 s` y `t_retroceso=0.85 s`, el carrete quedaba rozando las puntas de los dedos y al retroceder apenas `5 cm` seguía en `by=346 >= 344` dando falso positivo de agarre.
- **Solución**:
  - Empuje más firme y profundo (`vel_ciego` y `t_asentar` ajustados por perfil).
  - Retroceso más largo y umbral estricto `verif_y_min = 352` con `boca_cx_tol <= 38` -> **0 falsos positivos** verificados en pruebas reales.

### Fase 2 — Hito 2 (Entrega en zona de color, mapa IMU y TCS3472)
- **Bugs reales detectados y corregidos**:
  1. **Esquinas lejanas no detectadas**: `area_zona_min_hailo = 8500` era demasiado alto para triángulos en perspectiva (`1600–2000 px²`) -> bajado a `1200` con filtro de aspecto y excepción para triángulos cortados por los bordes izquierdo/derecho.
  2. **Esquina amarilla leída como carrete**: cajas laterales en `by >= 325` burlaban el filtro -> subida `--conf` a `0.55` y filtro geométrico para toda caja fuera de la boca central (`|cx - cx_centro| <= 75`).
  3. **Carrete dejado ~7 cm afuera de la zona**: la cámara por perspectiva parecía estar adentro mientras el TCS3472 seguía en `PISTA` -> se calibró el TCS3472 en vivo sobre las 6 superficies reales del tapete y se exigió confirmación física `piso == color_obj` en `EMPUJAR_ZONA`.
  4. **`AZUL` confundido con `NEGRO`/`PISTA`**: ambos tienen `C ~ 1450`, pero `AZUL` tiene `H = 190.3°` y `B > 1.15*R` mientras `NEGRO` tiene `H = 62°` y `B < R` -> se evalúa `AZUL` antes que `NEGRO` en `main.py`.
  5. **Logo negro central de la UVM disparando falso borde negro**: `borde_negro_cerca` por cámara se restringió a `y >= 275` y exclusivamente durante `ENTREGAR`.
  6. **Rueda izquierda rozando el portapilas**: `LIMITE_IZQ` reducido `3°` (`115 -> 112`) en `main.py` y `angulo_max_deg` a `22.0` en `hsv_uvm.json`.
  7. **Arranque desde cualquier esquina/borde y 4 bloques por color**: añadido `offset_mapa_yaw` auto-calibrable por la primera esquina vista y parámetro `--por-color 4`.

### Fase 3 — Hito 3 (Optimización de velocidad y grabación)
- Rampa de garra acelerada 4× (`GARRA_PASO_DEG=2.0`, `GARRA_PERIODO_MS=12`).
- Bucle principal subido de ~20 Hz (`sleep(0.03)`) a ~50 Hz (`sleep(0.005)`).
- Verificación de agarre fusionada con el giro inicial hacia la zona destino.
- Selección inteligente de objetivo (`bottom_y - 0.55 * |cx - cx_centro|`).
- Grabación directa a MP4 con `--grabar` + conversión H.264 `yuv420p` para compartir por WhatsApp.

### Fase 4 — Hito 4 (Validación multi-bloque 12/16, `GP21` y robustez de competencia)
- **Resultados verificados en pista**:
  - **4 bloques (`v5`)**: **`67.72 s`** (`4/4` confirmados por `TCS3472`, incluido `AZUL`, todos metidos `0.24 s` dentro de su triángulo).
  - **3 bloques con botón físico `GP21` (`v8`)**: **`49.04 s`** (`16.3 s/bloque`, `3/3` a la primera, `offset` convergiendo a `delta = -1.4°`).
  - **16 bloques con botón `GP21` (`oficial #1`)**: **`13/16` en `295.08 s`** (`verde 4/4`, `rojo 3/4`, `azul 3/4`, `amarillo 3/4`, parada limpia automática por `--tiempo-max 295`, 13/13 confirmados por `TCS3472`). Se detectaron `72.2 s` perdidos en bucles de borde lateral por el desvío `offset_cx_zona = ±26 px` + retroceso recto.
  - **12 bloques (`3/color`, `v9`, pista aleatorizada sin logos + botón `GP21`)**: **`12/12` (`100 %`) en `284.08 s`** (`4 min 44 s`), **12/12 agarres a la primera**, **12/12 entregas confirmadas por `TCS3472`**, 0 bucles repetidos de borde negro (1 solo escape con giro `±16°` resuelto en `2.5 s`), cruce circular de `offset_mapa_yaw` por `±180°` (`-175.1° -> +178.5° -> +160.4°`) a lo largo de `1,452°` de giro acumulado sin deriva.
  - **16 bloques (`4/color`, `v17`, botón `GP21` + cronómetro en vivo)**: `14/16` en `295.08 s` (`rojo 4/4`, `verde 4/4`, `amarillo 4/4`, `azul 2/4`), `14/14` confirmados por `TCS3472`, `0` bucles de borde negro, `0` salidas de pista ([ver video](https://team-los-cedros.github.io/Recolector_2026/#v17)).
  - **16 bloques (`4/color`, `v19`, botón `GP21` + HSV `amarillo`/`azul` recalibrado + `--sin-bloqueo-ae`)**: `15/16` en `295.07 s` (`rojo 4/4`, `verde 4/4`, `amarillo 4/4`, `azul 3/4`), `15/15` confirmados por `TCS3472`, `0` falsos positivos con la losa beige, `0` salidas de pista y parada limpia automática en `295.0 s` ([ver video](https://team-los-cedros.github.io/Recolector_2026/#v19)).
  - **16 bloques (`4/color`, `v20` con autoinicio `uvm-robot.service` + botón `GP21`)**: **récord `16/16` completado en `262.27 s` (`4 min 22 s`)** — 38 segundos por debajo del límite oficial de 5 minutos, terminación automática limpia tras 2 barridos de `360°` con pista vacía.
- **Bugs reales resueltos en esta fase**:
  1. **Vinilo `AZUL` confundido con línea negra en `borde_negro_cerca()` (`vision_opencv.py`)**: excluido azul oscuro (`94 <= H <= 136`, `S >= 50` o `B - R >= 25`), logrando confirmación física `piso=AZUL` del `TCS3472`.
  2. **Carrete verde en la garra leído como `ZONA:verde` (`vision_opencv.py`)**: `detectar_zonas()` descarta contornos pequeños dentro de la boca de la garra (`y >= 265, w < 190, A < 18000, |cx - cx_centro| <= 95`).
  3. **Falsos positivos por reflejo solar en piso amarillo y objetos sobre el horizonte (`vision_hailo.py`)**: filtro estricto `bottom_y < max(y_min, 100)` y `area_box > 18000.0` (incluso en boca central).
  4. **Conflicto al pasar/salir de otra esquina y sueltas prematuras (`prueba_recoleccion_opencv.py`)**: eliminada la suelta sin confirmación física de `TCS3472`; `BUSCAR_ZONA` centra el triángulo (`|cx - cx_centro| <= 145`) antes de acelerar, re-sincroniza el mapa si ve de frente una esquina completa y abre barrido libre tras `3.6 s`; solo retrocede por piso equivocado si entra de frente (`entrando_zona_equivocada`).
  5. **Bloque intruso en garra y salida limpia (`SOLTAR` / `VERIFICAR_AGARRE`)**: `VERIFICAR_AGARRE` inspecciona los 4 colores (adopta intrusos libres o libera si ya estaban en su esquina); `t_soltar_retroceso_s` subido a `0.55 s` con verificación visual antes de cerrar la garra.
  6. **Bucle repetido en borde negro lateral**: eliminado `offset_cx_zona = ±26` (siempre apunta al centro del triángulo) y añadido giro de escape `±16°` al retroceder según `ultimo_lado_negro()`.
  7. **Randomizador interactivo de pista limpia sin logos**: añadido en `src/pi5/herramientas/randomizador_pista.html`.
