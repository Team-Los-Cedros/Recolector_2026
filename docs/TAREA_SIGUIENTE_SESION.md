# Handoff — Tareas Pendientes para la Siguiente Sesión (16 bloques)

> Documento de relevo para el siguiente agente. Lee este archivo + `docs/ARQUITECTURA.md` antes de empezar.

## 1. Contexto verificado al cierre de la última sesión
- **Repositorio local**: `c:\Users\usuaio\Desktop\Claude\UVM-2026-Robot` (remoto: `https://github.com/Team-Los-Cedros/Recolector_2026`).
- **Directorio de trabajo en Pi 5**: `pi@192.168.0.115:~/PR1/src/pi5/recoleccion_uvm/` y `~/PR1/src/pico/` (llave SSH: `-i "$HOME\.ssh\id_ed25519_wro"`).
- **Nota de sincronización**: mientras `~/PR1/src/...` siga siendo la ruta activa en la Pi 5, sincronizar cambios desde `UVM-2026-Robot/src/...` (y mantener `PR1/src/...` actualizado si sigue usándose).
- **Reglas obligatorias**:
  1. Editar siempre primero en local y luego copiar por `scp` a la Pi 5 (y flashear Pico 2 con `bash ~/PR1/src/pico/deploy_pico.sh`).
  2. **Avisar siempre al usuario y esperar confirmación (`listo`) antes de ejecutar cualquier prueba en movimiento.**
  3. No hacer `git commit` / `git push` sin solicitud explícita del usuario.
  4. Mantener siempre activo el botón **STOP** (`http://192.168.0.115:8085/` y panel USB `http://127.0.0.1:8090/`).
- **Último rendimiento verificado (Turbo v3, 4 bloques)**:
  - **66 segundos** (`16.5 s/bloque`), **4/4 agarres a la primera**, **0 falsos positivos**, **0 salidas de línea negra**, auto-calibración IMU desde ángulos arbitrarios (`offset=-58.9°`, `-92.3°`), `LIMITE_IZQ=112` sin roce con portapilas, TCS3472 calibrado para las 6 superficies (`AZUL`, `NEGRO`, `BLANCO`, `ROJO`, `AMARILLO`, `VERDE`).

---

## 2. Plan ordenado para la siguiente sesión

### Paso 1 — Primera prueba con los 16 bloques (`--por-color 4`)
- Pedir confirmación al usuario y correr con grabación:
  ```bash
  cd ~/PR1/src/pi5/recoleccion_uvm
  python3 -u prueba_recoleccion_opencv.py \
    --modo recoleccion --detector hailo --entrega zona_color \
    --por-color 4 --auto --grabar /tmp/uvm_16bloques.mp4
  ```
- Observar y anotar:
  - Tiempo total (meta: `< 4 min 30 s`, límite oficial `5 min`).
  - Si algún bloque ya entregado dentro de su triángulo vuelve a ser elegido por `BUSCAR`.
  - Si al entregar el 3.° o 4.° bloque del mismo color se empujan bloques ya depositados hacia la línea negra.
  - Si la deriva acumulada del MPU6050 tras 3–4 minutos desvía `offset_mapa_yaw`.

### Paso 2 — Mejoras de lógica prioritarias (implementar según lo observado en Paso 1)
1. **Re-calibración continua de `offset_mapa_yaw` (anti-deriva IMU)**:
   - Cuando `TCS3472` confirme `piso == color_obj` y la cámara vea `zonas_c` centrada (`|z.rumbo_deg| <= 15°`), corregir suavemente `offset_mapa_yaw` para cancelar la deriva de `~0.05°/s` en rondas de 4–5 minutos.
2. **Filtro de carretes obstruidos en `elegir_objetivo`**:
   - Con 16 bloques en el diamante, evitar elegir un carrete que tenga otro carrete delante bloqueando el embudo (`by_otro > by_obj` y `|cx_otro - cx_obj| < 65`).
   - Opcional: dar pequeña bonificación a carretes cuya esquina destino esté más alineada con el rumbo actual.
3. **Entrega cuidadosa con varios bloques en la misma esquina**:
   - En la 2.ª–4.ª entrega del mismo color, confirmar que el freno inmediato al leer `piso == color_obj` no empuje bloques previos hacia la línea negra exterior.
4. **Cierre limpio de ronda (`FINALIZAR`)**:
   - Agregar `--tiempo-max` (p. ej. `295 s`) y parada limpia si completa 2 barridos de `360°` en `BUSCAR` sin encontrar bloques fuera de su zona.

### Paso 3 — Validación de competencia
- [ ] Probar arranque con el **botón físico `GP21`** (sin `--auto`).
- [ ] Probar arranque desde **esquina** y desde **borde** con los 16 bloques.
- [ ] Si se lleva al coliseo/sede de competencia, tomar 1 lectura rápida del TCS3472 por color (`C, R, G, B, H, S`) por si cambia la iluminación.
- [ ] Registrar nuevos tiempos y resultados en `docs/ITERACIONES.md` y actualizar `docs/ROADMAP_PENDIENTES.md`.
