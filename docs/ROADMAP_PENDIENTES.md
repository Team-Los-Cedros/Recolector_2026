# Tareas Pendientes y Mejoras de Lógica (Roadmap)

## Prioridad Alta (antes de competencia)
- [x] **Prueba completa con 16 bloques (`--por-color 4`) y 12 bloques aleatorizados (`--por-color 3`)**: validado `12/12` (`100 %`) en `284.1 s`, `15/16` en `295.07 s` (`v19`, `15/15` TCS3472) y **récord `16/16` en `262.27 s` (`4 min 22 s`)** con `uvm-robot.service` y parada limpia automática. Próxima mejora opcional: cortar ciclos repetidos de `REENCARAR` y desviar también cuando `lado_negro == 0` para bajar de `4 min`.
- [x] **Prueba de arranque con botón físico `GP21`** (sin `--auto`) y arranque desde esquinas/bordes: validado en múltiples corridas reales (`v6`–`v19`), con blindaje de calibración inicial cuando arranca pisando una esquina (`bottom_y < 310` y `color != piso_actual`).
- [ ] **Verificación del TCS3472 bajo la luz real del coliseo**: tomar 1 lectura rápida por color al llegar a la sede para confirmar que `AZUL`, `NEGRO` y `AMARILLO` mantienen margen limpio.
- [x] **Autoinicio en la Pi 5 (`uvm-robot.service`)**: servicio `systemd` instalado y habilitado (`src/pi5/systemd/uvm-robot.service`), arranca automáticamente al encender la Pi 5 con `--sin-bloqueo-ae` esperando el botón físico `GP21` y se rearma solo al terminar cada ronda.

## Mejoras de Lógica Propuestas

### 1. Re-calibración continua de `offset_mapa_yaw` (compensación de deriva del MPU6050) — ✅ Implementado y verificado
- Mezcla circular segura con `wrap_180` (`alpha = 0.35` / `0.55` tras calibración de borde) en cada entrega confirmada por `TCS3472` + re-sincronización visual frontal en `BUSCAR_ZONA` + barrido libre tras `3.6 s`. Validado a lo largo de `1,452°` de giro acumulado en rondas de casi 5 minutos.

### 2. Selección inteligente de objetivo para 16 bloques — ✅ Implementado y verificado
- Filtro `esta_obstruido()` (`by_otro > by_obj + 8` y `|cx_otro - cx_obj| < 65` considerando todos los carretes), bonificación por alineación angular hacia la esquina destino (`-0.12 * giro_entrega`), seguimiento del mismo objeto `(ultimo_cx, ultimo_by)` en `APROXIMAR`/`REENCARAR`/`ENTRAR_EN_GARRA` y detección/liberación de bloque intruso en `VERIFICAR_AGARRE`.

### 3. Manejo de bloques amontonados y entrega profunda dentro de la zona — ✅ Implementado y verificado
- Confirmación obligatoria de `TCS3472` antes de soltar + avance extra progresivo (`0.24 s` en el 1.° bloque, `0.12 s` en 2.°–3.°, `0.06 s` en el 4.°), retroceso de suelta `0.55 s` con verificación de garra vacía y escape con giro `±16°` ante borde negro lateral.

### 4. Fin limpio de ronda (`FINALIZAR`) por tiempo y barrido 360° — ✅ Implementado y verificado
- Parámetro `--tiempo-max 295` (validado en la ronda oficial de 16 bloques) + parada automática tras 2 barridos de `360°` (`720°`) sin bloques pendientes visibles, con paso corto al centro entre vueltas.

### 5. Compensación por nivel de batería
- **Observado en pruebas**: al final de sesiones largas (~2 h), al bajar la batería LiPo los giros de `BUSCAR_ZONA` y `VOLVER_CENTRO` se alargan varios segundos frente a batería recién cargada (`16.3 s/bloque` con batería llena vs `~23 s/bloque` descargada).
- **Mejora**: competir siempre con batería recién cargada y considerar reducir `t_volver_centro_max_s` o usar 2 perfiles (`bateria_llena` / `bateria_media`).

### 6. Respaldo con ultrasonido trasero (`US`)
- El firmware de la Pico 2 ya soporta `SensorUltrasonido` en `GP14/GP15` sin bloquear el bucle. Si se monta físicamente, usar lectura trasera `< 120 mm` para limitar retrocesos en pivotes cerca de muros.

## Otros Agregados Realizados
- **CAD 3D de carretes oficiales (`cad/`)**: modelo paramétrico en OpenSCAD (`carrete_uvm_v2.scad`) y malla lista para imprimir (`carrete_uvm_v2.stl`, `50×50 mm`, cintura `28 mm`, ángulo `45°` sin soportes, `~27–33 g` en PLA).
- **Panel web local de monitoreo (`src/pi5/herramientas/panel_pruebas_usb.py`)**: combina cámara USB 1080p + stream de la Pi 5 + botón de parada de emergencia en `http://127.0.0.1:8090/`.
