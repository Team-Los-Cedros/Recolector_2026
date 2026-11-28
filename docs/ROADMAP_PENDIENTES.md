# Tareas Pendientes y Mejoras de Lógica (Roadmap)

## Prioridad Alta (antes de competencia)
- [ ] **Prueba completa con 16 bloques (`--por-color 4`)**: validar tiempo total (< 5 min), congestión entre bloques cercanos y ausencia de re-agarre de bloques ya entregados dentro de su esquina.
- [ ] **Prueba de arranque con botón físico `GP21`** (sin `--auto`) y arranque desde las 4 esquinas y bordes de la pista.
- [ ] **Verificación del TCS3472 bajo la luz real del coliseo**: tomar 1 lectura rápida por color al llegar a la sede para confirmar que `AZUL`, `NEGRO` y `AMARILLO` mantienen margen limpio.
- [ ] **Autoinicio en la Pi 5 (opcional)**: servicio `systemd` o script de un clic para arrancar la ronda sin SSH el día del torneo.

## Mejoras de Lógica Propuestas

### 1. Re-calibración continua de `offset_mapa_yaw` (compensación de deriva del MPU6050)
- **Problema**: en una ronda larga de 4–5 minutos con 16 bloques, el giroscopio MPU6050 acumula deriva (`~0.05°/s`, hasta `~10–15°` en 4 minutos).
- **Mejora**: cada vez que `TCS3472` confirme una entrega (`piso == color_obj`) y la cámara vea centrada la zona (`|z.rumbo_deg| < 15°`), aplicar un filtro suave (`0.3 * nuevo_offset + 0.7 * offset_mapa_yaw`) para mantener el mapa IMU clavado a `±3°` durante los 5 minutos completos.

### 2. Selección inteligente de objetivo para 16 bloques (evitar colisiones y minimizar distancia)
- **Problema**: con 16 bloques en el diamante blanco, un bloque puede estar parcialmente detrás de otro o muy cerca de su propia esquina destino.
- **Mejora**:
  - Descartar temporalmente un objetivo si hay otro carrete bloqueando directamente el embudo delante de él (`by_otro > by_obj` y `|cx_otro - cx_obj| < 65`).
  - Bonificar objetivos cuyo color destino quede cerca del rumbo actual (reduce giros de 180°).

### 3. Manejo de bloques amontonados dentro de la zona de entrega
- **Problema**: al entregar el 3.° y 4.° carrete del mismo color, los anteriores ya estarán dentro del triángulo.
- **Mejora**: cuando `TCS3472` confirme `piso == color_obj` en entregas posteriores del mismo color, soltar de inmediato al entrar en la zona (sin empujar contra los bloques ya depositados para no sacarlos por la línea negra).

### 4. Fin limpio de ronda (`FINALIZAR`) por barrido 360°
- **Problema**: si por cualquier motivo falta 1 bloque o uno se cayó fuera de vista, el robot podría quedarse buscando indefinidamente hasta el límite de 5 minutos.
- **Mejora**: agregar límite de tiempo de ronda (`--tiempo-max 295`) y detención limpia si completa 2 vueltas de 360° en `BUSCAR` sin ver ningún bloque fuera de su zona.

### 5. Compensación por nivel de batería
- **Problema**: al bajar el voltaje de la batería LiPo, la velocidad real para el mismo PWM cae y los tiempos fijos (`t_asentar`, `t_retroceso`) se acortan en distancia.
- **Mejora**: medir velocidad real o mantener 2 perfiles en `hsv_uvm.json` (`bateria_llena` / `bateria_media`) y siempre competir con batería recién cargada.

### 6. Respaldo con ultrasonido trasero (`US`)
- El firmware de la Pico 2 ya soporta `SensorUltrasonido` en `GP14/GP15` sin bloquear el bucle. Si se monta físicamente, usar lectura trasera `< 120 mm` para limitar retrocesos en pivotes cerca de muros.

## Otros Agregados Realizados
- **CAD 3D de carretes oficiales (`cad/`)**: modelo paramétrico en OpenSCAD (`carrete_uvm_v2.scad`) y malla lista para imprimir (`carrete_uvm_v2.stl`, `50×50 mm`, cintura `28 mm`, ángulo `45°` sin soportes, `~27–33 g` en PLA).
- **Panel web local de monitoreo (`src/pi5/herramientas/panel_pruebas_usb.py`)**: combina cámara USB 1080p + stream de la Pi 5 + botón de parada de emergencia en `http://127.0.0.1:8090/`.
