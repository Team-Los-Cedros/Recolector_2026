#!/usr/bin/env python3
"""Prueba de recoleccion de 4 objetos (rojo, verde, azul, amarillo) con OpenCV.

Modos de ejecucion:
  --modo solo_vision   : solo camara + deteccion HSV + stream MJPEG (no abre Pico).
  --modo garra_test    : prueba segura de apertura/cierre de garra con robot quieto.
  --modo recoleccion   : rutina completa de busqueda, agarre y entrega/suelta.
"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import signal
import sys
import threading
import time

import cv2

from enlace_uvm import EnlaceUVM
from vision_opencv import (
    COLORES_VALIDOS,
    DeteccionColor,
    DetectorOpenCV,
    abrir_camara,
    cargar_config_hsv,
    esta_en_garra,
    tolerancia_zona_aprox,
)


DIR_ACTUAL = Path(__file__).resolve().parent
LIMITE_MJPEG = b"--uvmopencv"
COLORES_PISO_VALIDOS = ("ROJO", "VERDE", "AZUL", "AMARILLO")
# Mapa oficial de esquinas UVM (arrancando hacia el frente entre ROJO izq y AZUL der; +yaw = izq CCW)
RUMBO_ZONAS = {"rojo": 45.0, "azul": -45.0, "verde": 135.0, "amarillo": -135.0}


def wrap_180(ang_deg: float) -> float:
    return ((ang_deg + 180.0) % 360.0) - 180.0


class StreamWeb:
    """Servidor MJPEG ligero para ver en vivo que detecta OpenCV y parar de emergencia."""

    def __init__(self, puerto: int, al_detener=None):
        self.puerto = puerto
        self._al_detener = al_detener
        self._lock = threading.Condition()
        self._jpeg: bytes | None = None
        self._estado_json: bytes = b'{"iniciada":false,"transcurrido_s":0.0,"tiempo_max_s":295.0,"estado":"ESPERA","entregados":0,"total":0}'
        self._corriendo = True
        self._srv: ThreadingHTTPServer | None = None
        self._hilo: threading.Thread | None = None

    def actualizar_estado(
        self,
        *,
        iniciada: bool,
        transcurrido_s: float,
        tiempo_max_s: float,
        estado: str,
        entregados: int,
        total: int,
    ) -> None:
        import json

        payload = json.dumps(
            {
                "iniciada": iniciada,
                "transcurrido_s": round(max(0.0, transcurrido_s), 2),
                "tiempo_max_s": round(max(0.0, tiempo_max_s), 1),
                "estado": estado,
                "entregados": int(entregados),
                "total": int(total),
            }
        ).encode("utf-8")
        with self._lock:
            self._estado_json = payload

    def publicar(self, frame_bgr):
        ok, buf = cv2.imencode(".jpg", frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            return
        with self._lock:
            self._jpeg = buf.tobytes()
            self._lock.notify_all()

    def iniciar(self):
        stream = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                return

            def _responder_stop(self):
                if stream._al_detener is not None:
                    try:
                        stream._al_detener()
                    except Exception:
                        pass
                body = b'{"stopped": true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.end_headers()

            def do_POST(self):
                if self.path.startswith("/stop"):
                    self._responder_stop()
                    return
                self.send_response(404)
                self.end_headers()

            def do_GET(self):
                if self.path.startswith("/stop"):
                    self._responder_stop()
                    return
                if self.path.startswith("/status"):
                    with stream._lock:
                        body = stream._estado_json
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path == "/stream.mjpg":
                    self.send_response(200)
                    self.send_header(
                        "Content-Type",
                        "multipart/x-mixed-replace; boundary=uvmopencv",
                    )
                    self.end_headers()
                    while stream._corriendo:
                        with stream._lock:
                            stream._lock.wait(timeout=0.5)
                            data = stream._jpeg
                        if data is None:
                            continue
                        try:
                            self.wfile.write(
                                LIMITE_MJPEG
                                + b"\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                + str(len(data)).encode()
                                + b"\r\n\r\n"
                                + data
                                + b"\r\n"
                            )
                        except OSError:
                            break
                    return

                html = (
                    "<html><head><meta charset='utf-8'>"
                    "<title>UVM OpenCV - 4 Colores</title></head>"
                    "<body style='background:#111;color:#eee;font-family:sans-serif;margin:16px'>"
                    "<div style='display:flex;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:12px'>"
                    "<h3 style='margin:0'>UVM OpenCV - 4 Colores</h3>"
                    "<span id='timer' style='background:#1e293b;border:1px solid #334155;border-radius:8px;"
                    "padding:8px 14px;font-family:monospace;font-size:20px;font-weight:700;color:#38bdf8'>00:00.0</span>"
                    "<span id='prog' style='font-size:16px;font-weight:700;color:#4ade80'>0/0</span>"
                    "<button id='btnStop' onclick='parar()' style='background:#dc2626;color:#fff;"
                    "border:none;border-radius:8px;padding:12px 24px;font-size:18px;font-weight:700;"
                    "cursor:pointer'>PARADA DE EMERGENCIA (STOP)</button>"
                    "<span id='estadoStop' style='color:#aaa'></span></div>"
                    "<img src='/stream.mjpg' style='max-width:100%;border:1px solid #444;border-radius:6px'/>"
                    "<script>"
                    "function fmt(s){const m=Math.floor(s/60);const r=(s%60).toFixed(1).padStart(4,'0');"
                    "return String(m).padStart(2,'0')+':'+r;}"
                    "async function poll(){try{const d=await (await fetch('/status')).json();"
                    "document.getElementById('timer').textContent=fmt(d.transcurrido_s||0)+' / '+fmt(d.tiempo_max_s||295);"
                    "document.getElementById('prog').textContent=(d.entregados||0)+'/'+(d.total||0)+' ('+(d.estado||'')+')';}"
                    "catch(e){}}"
                    "setInterval(poll,250);poll();"
                    "async function parar(){const el=document.getElementById('estadoStop');"
                    "el.textContent='Enviando STOP...';try{await fetch('/stop',{method:'POST'});"
                    "el.textContent='DETENIDO';el.style.color='#f87171';}catch(e){el.textContent='Error: '+e;}}"
                    "window.addEventListener('keydown',e=>{if(e.code==='Space'||e.key==='Escape'){e.preventDefault();parar();}});"
                    "</script></body></html>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)

        self._srv = ThreadingHTTPServer(("0.0.0.0", self.puerto), Handler)
        self._hilo = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._hilo.start()

    def cerrar(self):
        self._corriendo = False
        with self._lock:
            self._lock.notify_all()
        if self._srv is not None:
            try:
                self._srv.shutdown()
                self._srv.server_close()
            except Exception:
                pass


def esperar_boton_gp21(enlace: EnlaceUVM) -> bool:
    """Espera el boton fisico en GP21 manteniendo watchdog activo en cero."""
    try:
        import RPi.GPIO as GPIO
    except Exception as exc:
        print(f"[-] No se pudo abrir RPi.GPIO ({exc}); usa --auto en banco.")
        return False

    pin = 21
    GPIO.setmode(GPIO.BCM)
    GPIO.setup(pin, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    enlace.led("BLINK")
    print("[LISTO] LED parpadeando. Pulsa el boton (GP21) para iniciar...")
    try:
        while GPIO.input(pin) == GPIO.HIGH:
            enlace.enviar(0, 0.0)
            time.sleep(0.05)
        print("[START] Boton pulsado.")
        return True
    finally:
        enlace.led("OFF")
        try:
            GPIO.cleanup()
        except Exception:
            pass


def esperar_garra(enlace: EnlaceUVM, objetivo_deg: float, timeout_s: float) -> bool:
    t0 = time.monotonic()
    while (time.monotonic() - t0) < timeout_s:
        enlace.enviar(0, 0.0, garra=objetivo_deg)
        actual = enlace.garra_deg()
        if actual is not None and abs(actual - objetivo_deg) <= 1.5:
            return True
        time.sleep(0.02)
    return False


def esta_obstruido(
    obj: DeteccionColor,
    todos: list[DeteccionColor],
    margen_cx_px: int = 65,
    margen_by_px: int = 8,
) -> bool:
    """True si otro carrete esta mas cerca y bloquea el pasillo frontal hacia obj."""
    for otro in todos:
        if otro is obj:
            continue
        if otro.bottom_y > (obj.bottom_y + margen_by_px) and abs(otro.cx - obj.cx) < margen_cx_px:
            return True
    return False


def elegir_objetivo(
    objetos: list[DeteccionColor],
    pendientes: list[str],
    evitar: str | None = None,
    cx_centro: float = 320.0,
    todos_objetos: list[DeteccionColor] | None = None,
    yaw_actual: float | None = None,
    offset_mapa_yaw: float | None = None,
) -> DeteccionColor | None:
    cands = [d for d in objetos if d.color in pendientes and d.color != evitar]
    if not cands and evitar is None:
        cands = [d for d in objetos if d.color in pendientes]
    if not cands:
        return None

    obstaculos = todos_objetos if todos_objetos is not None else objetos
    libres = [d for d in cands if not esta_obstruido(d, obstaculos)]
    pool = libres if libres else cands

    def puntaje(d: DeteccionColor) -> float:
        score = d.bottom_y - 0.55 * abs(d.cx - cx_centro)
        if yaw_actual is not None and offset_mapa_yaw is not None and d.color in RUMBO_ZONAS:
            rumbo_agarre = yaw_actual - d.rumbo_deg
            rumbo_zona = wrap_180(RUMBO_ZONAS[d.color] + offset_mapa_yaw)
            giro_entrega = abs(wrap_180(rumbo_zona - rumbo_agarre))
            score -= 0.12 * giro_entrega
        return score

    return max(pool, key=puntaje)


def retroceder_recto(
    enlace: EnlaceUVM,
    vel_retro: int,
    duracion_s: float,
    activo=lambda: True,
    angulo: float = 0.0,
) -> None:
    t0 = time.monotonic()
    while activo() and (time.monotonic() - t0) < duracion_s:
        enlace.enviar(vel_retro, angulo)
        time.sleep(0.03)
    enlace.detener()


def esta_en_su_zona(det: DeteccionColor, zonas: list[DeteccionColor]) -> bool:
    for z in zonas:
        if z.color != det.color:
            continue
        zx, zy, zw, zh = z.bbox
        if (zx - 8) <= det.cx <= (zx + zw + 8) and (zy - 8) <= det.bottom_y <= (zy + zh + 12):
            return True
    return False


def elegir_mismo_objeto(
    objetos: list[DeteccionColor],
    zonas: list[DeteccionColor],
    color: str | None,
    ultimo_cx: int,
    ultimo_by: int,
    cx_centro: float,
    excluir_en_zona: bool = True,
) -> list[DeteccionColor]:
    """Filtra objetos del color activo fuera de su esquina y prioriza cercania al rastro previo."""
    if not color:
        return []
    cands = [
        d
        for d in objetos
        if d.color == color
        and (
            not excluir_en_zona
            or (d.bottom_y >= 320 and abs(d.cx - cx_centro) <= 70)
            or not esta_en_su_zona(d, zonas)
        )
    ]
    if len(cands) <= 1:
        return cands
    cands.sort(key=lambda d: ((d.cx - ultimo_cx) ** 2 + (d.bottom_y - ultimo_by) ** 2) ** 0.5)
    return cands


def objeto_sigue_en_suelo(
    objetos: list[DeteccionColor],
    color: str,
    cx_prev: int,
    cy_prev: int,
    umbral_px: int,
) -> bool:
    for det in objetos:
        if det.color != color:
            continue
        if abs(det.cx - cx_prev) <= umbral_px and abs(det.bottom_y - cy_prev) <= umbral_px:
            return True
    return False


def crear_detector(args, cfg: dict):
    if getattr(args, "detector", "opencv") == "hailo":
        from vision_hailo import DetectorHailo

        return DetectorHailo(cfg, args.hef, score_min=args.conf)
    return DetectorOpenCV(cfg)


def ejecutar_solo_vision(args, cfg: dict, colores: tuple[str, ...]):
    frame_cfg = cfg.get("frame", {})
    cam = abrir_camara(
        ancho=int(frame_cfg.get("ancho", 640)),
        alto=int(frame_cfg.get("alto", 360)),
        sensor=tuple(frame_cfg.get("sensor", [2304, 1296])),
        bloquear_ae=not args.sin_bloqueo_ae,
    )
    detector = crear_detector(args, cfg)
    web = StreamWeb(args.puerto_web)
    web.iniciar()
    modo_txt = f"SOLO_VISION ({args.detector.upper()})"
    print(f"[+] Stream {args.detector.upper()} activo en http://0.0.0.0:{args.puerto_web}")

    corriendo = True

    def parar(*_):
        nonlocal corriendo
        corriendo = False

    signal.signal(signal.SIGINT, parar)
    signal.signal(signal.SIGTERM, parar)

    t0 = time.monotonic()
    ultimo_log = 0.0
    muestra_guardada = False
    y_abrir = cfg.get("control", {}).get("y_abrir_frac", 0.68)

    try:
        while corriendo:
            if args.segundos > 0 and (time.monotonic() - t0) >= args.segundos:
                break
            frame = cam.capture_array()[:, :, :3]
            objetos, zonas = detector.detectar(frame, colores=colores)
            objetivo = objetos[0] if objetos else None
            vis = detector.anotar_frame(
                frame,
                objetos,
                zonas,
                objetivo=objetivo,
                estado=modo_txt,
                y_abrir_frac=y_abrir,
                pendientes=list(colores),
            )
            web.publicar(vis)

            if args.guardar_muestra and not muestra_guardada and (time.monotonic() - t0) > 0.6:
                cv2.imwrite(args.guardar_muestra, vis)
                muestra_guardada = True
                print(f"[+] Muestra anotada guardada en {args.guardar_muestra}")

            ahora = time.monotonic()
            if (ahora - ultimo_log) >= 0.5:
                resumen = ", ".join(
                    f"{d.color}(cx={d.cx},by={d.bottom_y},A={int(d.area)})"
                    for d in objetos[:6]
                )
                print(f"[VISION] objetos={len(objetos)} zonas={len(zonas)} :: {resumen or 'ninguno'}")
                ultimo_log = ahora
            time.sleep(0.03)
    finally:
        if args.guardar_muestra and not muestra_guardada:
            frame = cam.capture_array()[:, :, :3]
            objetos, zonas = detector.detectar(frame, colores=colores)
            vis = detector.anotar_frame(frame, objetos, zonas, estado=modo_txt, y_abrir_frac=y_abrir)
            cv2.imwrite(args.guardar_muestra, vis)
            print(f"[+] Muestra anotada guardada en {args.guardar_muestra}")
        if hasattr(detector, "cerrar"):
            detector.cerrar()
        web.cerrar()
        cam.stop()


def ejecutar_garra_test(args, cfg: dict):
    ctrl = cfg["control"]
    g_cerrada = float(ctrl["garra_cerrada"])
    g_abierta = float(ctrl["garra_abierta"])
    timeout = float(ctrl["t_confirmar_garra_s"])

    enlace = EnlaceUVM(puerto=args.puerto_pico)
    try:
        time.sleep(0.3)
        print(f"[GARRA_TEST] Telemetria inicial: garra={enlace.garra_deg()}, wd={enlace.watchdog_ok()}")
        print(f"[GARRA_TEST] Abriendo a {g_abierta} deg...")
        ok_abrir = esperar_garra(enlace, g_abierta, timeout)
        print(f"[GARRA_TEST] Abrir ok={ok_abrir}, lectura={enlace.garra_deg()}")
        time.sleep(1.0)
        print(f"[GARRA_TEST] Cerrando a {g_cerrada} deg...")
        ok_cerrar = esperar_garra(enlace, g_cerrada, timeout)
        print(f"[GARRA_TEST] Cerrar ok={ok_cerrar}, lectura={enlace.garra_deg()}")
    finally:
        enlace.cerrar()


def ejecutar_recoleccion(args, cfg: dict, colores: tuple[str, ...]):
    ctrl = cfg["control"]
    g_cerrada = float(ctrl["garra_cerrada"])
    g_abierta = float(ctrl["garra_abierta"])
    vel_busqueda = int(ctrl["vel_busqueda"])
    vel_aprox = int(ctrl["vel_aprox"])
    vel_aprox_fina = int(ctrl.get("vel_aprox_fina", 16))
    vel_ciego = int(ctrl["vel_ciego"])
    vel_entrega = int(ctrl.get("vel_entrega", vel_aprox))
    vel_retro = int(ctrl["vel_retroceso"])
    kp = float(ctrl["kp_direccion"])
    kp_zona = float(ctrl.get("kp_zona", 0.14))
    ang_max = float(ctrl["angulo_max_deg"])
    ang_busq = float(ctrl["angulo_busqueda_deg"])
    y_zona_inicio = int(ctrl.get("y_zona_aprox_inicio", 195))
    err_lejos = float(ctrl.get("err_x_zona_lejos_px", 65))
    err_cerca = float(ctrl.get("err_x_zona_cerca_px", 34))
    y_abrir_px = int(float(ctrl["y_abrir_frac"]) * int(cfg["frame"]["alto"]))
    t_asentar = float(ctrl.get("t_asentar_garra_s", 0.18))
    t_entrar_max = float(ctrl.get("t_entrar_max_s", 1.6))
    t_entrar_zona = float(ctrl.get("t_entrar_zona_s", 0.45))
    t_entrega_timeout = float(ctrl.get("t_entrega_timeout_s", 25.0))
    giro_volver_deg = float(ctrl.get("giro_volver_centro_deg", 145.0))
    t_volver_max = float(ctrl.get("t_volver_centro_max_s", 5.0))
    t_retro = float(ctrl["t_retroceso_s"])
    t_reencare = float(ctrl["t_reencare_s"])
    t_soltar_retro = float(ctrl["t_soltar_retroceso_s"])
    t_garra = float(ctrl["t_confirmar_garra_s"])
    boca_y_min = int(ctrl.get("boca_y_min", 340))
    verif_y_min = int(ctrl.get("verif_y_min", 344))
    boca_cx_tol = int(ctrl.get("boca_cx_tol_px", 60))
    area_zona_entrega = float(cfg.get("filtros_objeto", {}).get("area_zona_entrega", 45000))

    frame_cfg = cfg.get("frame", {})
    cam = abrir_camara(
        ancho=int(frame_cfg.get("ancho", 640)),
        alto=int(frame_cfg.get("alto", 360)),
        sensor=tuple(frame_cfg.get("sensor", [2304, 1296])),
        bloquear_ae=not args.sin_bloqueo_ae,
    )
    detector = crear_detector(args, cfg)
    enlace = EnlaceUVM(puerto=args.puerto_pico)

    corriendo = True

    def parar(*_):
        nonlocal corriendo
        corriendo = False

    def parar_emergencia():
        nonlocal corriendo
        corriendo = False
        print("[EMERGENCIA] STOP web recibido -> deteniendo robot.")
        enlace.detener()

    web = StreamWeb(args.puerto_web, al_detener=parar_emergencia)
    web.iniciar()
    grabador = None
    if getattr(args, "grabar", ""):
        ruta_video = Path(args.grabar)
        ruta_video.parent.mkdir(parents=True, exist_ok=True)
        grabador = cv2.VideoWriter(
            str(ruta_video),
            cv2.VideoWriter_fourcc(*"mp4v"),
            20.0,
            (detector.ancho, detector.alto),
        )
        print(f"[VIDEO] Grabando en {ruta_video}")

    signal.signal(signal.SIGINT, parar)
    signal.signal(signal.SIGTERM, parar)

    por_color = max(1, int(getattr(args, "por_color", 4)))
    tiempo_max = float(getattr(args, "tiempo_max", 295.0))
    restantes_por_color = {c: por_color for c in colores}
    pendientes = list(colores)
    recolectados: list[str] = []
    estado = "BUSCAR"
    estado_prev = ""
    t_estado = time.monotonic()
    t_sin_ver = time.monotonic()
    color_activo: str | None = None
    evitar_color: str | None = None
    ultimo_cx = detector.ancho // 2
    ultimo_by = y_abrir_px
    reencare_dir = 1.0
    intentos_color = 0
    abortos_negro_color = 0
    t_asentar_inicio: float | None = None
    entrega_fase = "BUSCAR_ZONA"
    t_fase_entrega = 0.0
    t_ultima_zona = 0.0
    ultima_ang_zona = 0.0
    yaw_inicio_vuelta = 0.0
    dir_busq_zona = 1.0
    t_piso_confirmado: float | None = None
    offset_mapa_yaw: float | None = None
    mapa_cal_borde = False
    mapa_recalibrado_entrega = False
    muestra_zona_centrada: tuple[float, float, float] | None = None
    ignorar_imu_entrega = False
    reintentos_borde_entrega = 0
    yaw_busqueda_acum = 0.0
    ultimo_yaw_busqueda: float | None = None
    paso_centro_barrido = False
    t_inicio_barrido = time.monotonic()
    t_inicio_ronda = time.monotonic()

    try:
        if not args.auto:
            if not esperar_boton_gp21(enlace):
                return
        else:
            print("[START] Arranque automatico (--auto).")

        t_inicio_ronda = time.monotonic()
        enlace.fijar_cero()
        esperar_garra(enlace, g_cerrada, t_garra)

        while corriendo and pendientes:
            ahora = time.monotonic()
            t_ronda = ahora - t_inicio_ronda
            if tiempo_max > 0.0 and t_ronda >= tiempo_max:
                enlace.detener()
                print(
                    f"[FINALIZAR] Tiempo maximo de ronda alcanzado ({t_ronda:.1f}s >= {tiempo_max:.0f}s). Parada limpia."
                )
                break

            if estado == "BUSCAR" and estado_prev != "BUSCAR":
                yaw_busqueda_acum = 0.0
                ultimo_yaw_busqueda = enlace.heading() if enlace.heading_valido() else None
                paso_centro_barrido = False
                t_inicio_barrido = ahora
            estado_prev = estado

            frame = cam.capture_array()[:, :, :3]
            objetos, zonas = detector.detectar(frame, colores=tuple(pendientes))
            objetivo = None
            piso_actual = enlace.color_piso()
            en_esquina_visual = any(z.area >= 15000.0 for z in zonas)
            negro_cam = (
                detector.borde_negro_cerca(frame)
                if (estado == "ENTREGAR" or en_esquina_visual)
                else False
            )

            # Auto-orienta el mapa de las 4 esquinas al inicio (solo con garra vacia y mirando esquinas lejanas)
            if (
                offset_mapa_yaw is None
                and estado in ("BUSCAR", "APROXIMAR")
                and enlace.heading_valido()
            ):
                piso_inicio_zona = (piso_actual or "").lower()
                candidatas_cal = [
                    z_c
                    for z_c in zonas
                    if z_c.area >= 1800.0
                    and z_c.bottom_y < 310
                    and z_c.color in RUMBO_ZONAS
                    and z_c.color != piso_inicio_zona
                ]
                sin_borde = [
                    z_c
                    for z_c in candidatas_cal
                    if z_c.bbox[0] > 10 and (z_c.bbox[0] + z_c.bbox[2]) < (detector.ancho - 10)
                ]
                elegidas_cal = sin_borde if sin_borde else candidatas_cal
                if elegidas_cal:
                    z_cal = elegidas_cal[0]
                    yaw_hacia_z = enlace.heading() - z_cal.rumbo_deg
                    offset_mapa_yaw = wrap_180(yaw_hacia_z - RUMBO_ZONAS[z_cal.color])
                    mapa_cal_borde = not bool(sin_borde)
                    print(
                        f"[MAPA] Orientacion IMU auto-calibrada via ZONA:{z_cal.color} -> offset={offset_mapa_yaw:+.1f} deg"
                    )

            if estado in ("BUSCAR", "APROXIMAR", "ENTRAR_EN_GARRA") and (
                (piso_actual == "NEGRO" or negro_cam) and en_esquina_visual
            ):
                if estado == "ENTRAR_EN_GARRA" and t_asentar_inicio is not None and piso_actual != "NEGRO":
                    enlace.detener()
                    print(
                        f"[SEGURIDAD] Borde negro en camara con carrete en boca -> CERRAR_GARRA inmediato"
                    )
                    estado = "CERRAR_GARRA"
                    t_estado = time.monotonic()
                    continue
                print(
                    f"[SEGURIDAD] Borde negro detectado en {estado} (piso={piso_actual}, cam={negro_cam}) -> retrocediendo"
                )
                lado_nb = detector.ultimo_lado_negro() if hasattr(detector, "ultimo_lado_negro") else 0
                ang_nb = -16.0 * lado_nb if lado_nb != 0 else 16.0
                retroceder_recto(enlace, vel_retro, 0.9, lambda: corriendo, angulo=ang_nb)
                if estado == "ENTRAR_EN_GARRA":
                    esperar_garra(enlace, g_cerrada, t_garra)
                if estado in ("APROXIMAR", "ENTRAR_EN_GARRA") and color_activo is not None:
                    abortos_negro_color += 1
                    if abortos_negro_color >= 2:
                        evitar_color = color_activo
                        abortos_negro_color = 0
                        print(
                            f"[SEGURIDAD] {color_activo} bloqueado junto a borde negro (2 veces) -> cambiando a otro color"
                        )
                estado = "BUSCAR"
                t_estado = time.monotonic()
                t_sin_ver = t_estado - 0.5
                continue

            if estado == "BUSCAR":
                # Si por accidente quedo un bloque atrapado dentro de la garra, liberarlo antes de buscar otro
                atrapado_boca = [
                    d
                    for d in objetos
                    if d.bottom_y >= (verif_y_min - 4)
                    and abs(d.cx - detector.cx_centro) <= 42
                ]
                if atrapado_boca:
                    print(
                        f"[SEGURIDAD] Bloque {atrapado_boca[0].color} atrapado en garra durante BUSCAR -> soltando y retrocediendo"
                    )
                    enlace.detener()
                    esperar_garra(enlace, g_abierta, t_garra)
                    retroceder_recto(enlace, vel_retro, t_soltar_retro, lambda: corriendo)
                    esperar_garra(enlace, g_cerrada, t_garra)
                    t_sin_ver = time.monotonic()
                    continue

                objetos_disponibles = [
                    d
                    for d in objetos
                    if not esta_en_su_zona(d, zonas)
                    and not (
                        d.bottom_y >= 335
                        and abs(d.cx - detector.cx_centro) >= 180
                    )
                ]
                det = elegir_objetivo(
                    objetos_disponibles,
                    pendientes,
                    evitar=evitar_color if len(pendientes) > 1 else None,
                    cx_centro=detector.cx_centro,
                    todos_objetos=objetos,
                    yaw_actual=enlace.heading() if enlace.heading_valido() else None,
                    offset_mapa_yaw=offset_mapa_yaw,
                )
                if det is not None:
                    color_activo = det.color
                    evitar_color = None
                    ultimo_cx = det.cx
                    ultimo_by = det.bottom_y
                    intentos_color = 0
                    estado = "APROXIMAR"
                    t_estado = ahora
                    objetivo = det
                    print(f"[FSM] Objetivo encontrado: {color_activo} (cx={det.cx}, by={det.bottom_y})")
                else:
                    if enlace.heading_valido():
                        yaw_now = enlace.heading()
                        if ultimo_yaw_busqueda is not None:
                            yaw_busqueda_acum += abs(wrap_180(yaw_now - ultimo_yaw_busqueda))
                        ultimo_yaw_busqueda = yaw_now

                    if yaw_busqueda_acum >= 360.0 and not paso_centro_barrido:
                        paso_centro_barrido = True
                        evitar_color = None
                        print(
                            f"[BUSCAR] 1er barrido 360 deg sin bloques ({yaw_busqueda_acum:.0f} deg) -> paso corto e inicio 2do barrido"
                        )
                        if piso_actual != "NEGRO" and not any(z.bottom_y >= 240 for z in zonas):
                            t_paso = time.monotonic()
                            while corriendo and (time.monotonic() - t_paso) < 0.38:
                                if enlace.color_piso() == "NEGRO":
                                    break
                                enlace.enviar(vel_aprox_fina, 0.0)
                                time.sleep(0.02)
                            enlace.detener()
                        ultimo_yaw_busqueda = enlace.heading() if enlace.heading_valido() else None
                        continue

                    if yaw_busqueda_acum >= 720.0 or (
                        not enlace.heading_valido() and (ahora - t_inicio_barrido) >= 28.0
                    ):
                        enlace.detener()
                        print(
                            f"[FINALIZAR] 2 barridos de 360 deg completados ({yaw_busqueda_acum:.0f} deg) sin bloques pendientes visibles. Parada limpia."
                        )
                        break

                    # Pivote rapido en 3 puntos si no hay detecciones en la vista actual
                    if (ahora - t_sin_ver) > 0.15:
                        ciclo_b = (ahora - t_sin_ver) % 1.4
                        if ciclo_b < 0.7:
                            enlace.enviar(vel_busqueda, ang_busq)
                        else:
                            enlace.enviar(vel_retro, -ang_busq)
                    else:
                        enlace.enviar(0, 0.0)
                    if (ahora - t_sin_ver) > 2.5:
                        evitar_color = None

            elif estado == "APROXIMAR":
                candidatos = elegir_mismo_objeto(
                    objetos, zonas, color_activo, ultimo_cx, ultimo_by, detector.cx_centro
                )
                if candidatos:
                    det = candidatos[0]
                    objetivo = det
                    ultimo_cx = det.cx
                    ultimo_by = det.bottom_y
                    t_sin_ver = ahora
                    err_x = det.cx - detector.cx_centro
                    tol = tolerancia_zona_aprox(
                        det.bottom_y,
                        y_zona_inicio,
                        y_abrir_px,
                        err_lejos,
                        err_cerca,
                    )

                    if det.bottom_y >= y_zona_inicio + 12 and abs(err_x) > tol:
                        reencare_dir = 1.0 if err_x > 0 else -1.0
                        estado = "REENCARAR"
                        t_estado = ahora
                        print(
                            f"[FSM] Fuera de zona aprox (by={det.bottom_y}, err={err_x:+.0f}px > tol={tol:.0f}) -> REENCARAR"
                        )
                    elif det.bottom_y >= y_abrir_px:
                        if abs(err_x) > err_cerca:
                            reencare_dir = 1.0 if err_x > 0 else -1.0
                            estado = "REENCARAR"
                            t_estado = ahora
                            print(f"[FSM] Descentrado en puerta (err={err_x:+.0f}px) -> REENCARAR")
                        else:
                            enlace.detener()
                            estado = "ABRIR_GARRA"
                            t_estado = ahora
                    else:
                        vel_cmd = vel_aprox_fina if det.bottom_y >= y_zona_inicio else vel_aprox
                        ang = max(-ang_max, min(ang_max, -kp * err_x))
                        enlace.enviar(vel_cmd, ang)
                else:
                    if (ahora - t_sin_ver) < 0.35:
                        enlace.enviar(vel_aprox_fina, 0.0)
                    elif ultimo_by >= y_abrir_px - 10 and abs(ultimo_cx - detector.cx_centro) <= err_cerca:
                        enlace.detener()
                        estado = "ABRIR_GARRA"
                        t_estado = ahora
                    else:
                        estado = "BUSCAR"
                        t_estado = ahora
                        t_sin_ver = ahora

            elif estado == "REENCARAR":
                candidatos = elegir_mismo_objeto(
                    objetos, zonas, color_activo, ultimo_cx, ultimo_by, detector.cx_centro
                )
                if candidatos:
                    ultimo_cx = candidatos[0].cx
                    ultimo_by = candidatos[0].bottom_y
                centrado = bool(
                    (ahora - t_estado) >= 0.4
                    and candidatos
                    and (
                        abs(candidatos[0].cx - detector.cx_centro) <= 18
                        or candidatos[0].bottom_y <= y_zona_inicio - 15
                    )
                )
                if not centrado and (ahora - t_estado) < t_reencare:
                    enlace.enviar(vel_retro, reencare_dir * ang_max)
                else:
                    enlace.detener()
                    estado = "APROXIMAR"
                    t_estado = ahora
                    t_sin_ver = ahora

            elif estado == "ABRIR_GARRA":
                enlace.detener()
                ok = esperar_garra(enlace, g_abierta, t_garra)
                print(f"[FSM] Garra abierta ({ok}) -> ENTRAR_EN_GARRA")
                estado = "ENTRAR_EN_GARRA"
                t_estado = time.monotonic()
                t_sin_ver = t_estado
                t_asentar_inicio = None

            elif estado == "ENTRAR_EN_GARRA":
                if t_asentar_inicio is not None:
                    if (ahora - t_asentar_inicio) < t_asentar:
                        candidatos = elegir_mismo_objeto(
                            objetos, zonas, color_activo, ultimo_cx, ultimo_by, detector.cx_centro
                        )
                        if candidatos:
                            ang = max(
                                -12.0,
                                min(12.0, -kp * (candidatos[0].cx - detector.cx_centro)),
                            )
                            enlace.enviar(vel_ciego, ang)
                        else:
                            enlace.enviar(vel_ciego, 0.0)
                    else:
                        enlace.detener()
                        estado = "CERRAR_GARRA"
                        t_estado = time.monotonic()
                elif (ahora - t_estado) >= t_entrar_max:
                    enlace.detener()
                    print("[FSM] Timeout ENTRAR_EN_GARRA -> CERRAR_GARRA")
                    estado = "CERRAR_GARRA"
                    t_estado = time.monotonic()
                else:
                    candidatos = elegir_mismo_objeto(
                        objetos, zonas, color_activo, ultimo_cx, ultimo_by, detector.cx_centro
                    )
                    if candidatos:
                        det = candidatos[0]
                        objetivo = det
                        ultimo_cx = det.cx
                        ultimo_by = det.bottom_y
                        t_sin_ver = ahora
                        err_x = det.cx - detector.cx_centro
                        if esta_en_garra(
                            [det],
                            color_activo,
                            detector.cx_centro,
                            boca_y_min=boca_y_min,
                            boca_cx_tol=min(boca_cx_tol, 20),
                        ):
                            t_asentar_inicio = ahora
                            print(
                                f"[FSM] En boca (cx={det.cx}, by={det.bottom_y}, A={int(det.area)}) -> asentar {t_asentar:.2f}s"
                            )
                            enlace.enviar(vel_ciego, 0.0)
                        else:
                            ang = max(-12.0, min(12.0, -kp * err_x))
                            enlace.enviar(vel_ciego, ang)
                    else:
                        if ultimo_by >= boca_y_min - 4 and abs(ultimo_cx - detector.cx_centro) <= 24:
                            t_asentar_inicio = ahora
                            print(
                                f"[FSM] Perdido en boca (ultimo_cx={ultimo_cx}, ultimo_by={ultimo_by}) -> asentar {t_asentar:.2f}s"
                            )
                            enlace.enviar(vel_ciego, 0.0)
                        elif (ahora - t_sin_ver) < 0.4:
                            enlace.enviar(vel_ciego, 0.0)
                        else:
                            enlace.detener()
                            print(
                                f"[FSM] Perdido en ENTRAR_EN_GARRA (ultimo_by={ultimo_by}) -> CERRAR_GARRA"
                            )
                            estado = "CERRAR_GARRA"
                            t_estado = time.monotonic()

            elif estado == "CERRAR_GARRA":
                enlace.detener()
                cv2.imwrite(
                    "/tmp/uvm_cerrar.jpg",
                    detector.anotar_frame(
                        frame,
                        objetos,
                        zonas,
                        objetivo=objetivo,
                        estado="CERRAR_GARRA",
                        y_abrir_frac=float(ctrl["y_abrir_frac"]),
                        pendientes=pendientes,
                    ),
                )
                ok = esperar_garra(enlace, g_cerrada, t_garra)
                print(f"[FSM] Garra cerrada ({ok}) -> VERIFICAR_AGARRE")
                estado = "VERIFICAR_AGARRE"
                t_estado = time.monotonic()

            elif estado == "VERIFICAR_AGARRE":
                if (ahora - t_estado) < t_retro:
                    if offset_mapa_yaw is not None and enlace.heading_valido():
                        rumbo_v = wrap_180(RUMBO_ZONAS.get(color_activo, 0.0) + offset_mapa_yaw)
                        err_v = wrap_180(rumbo_v - enlace.heading())
                        ang_v = -ang_max if err_v >= 0.0 else ang_max
                    else:
                        ang_v = 0.0
                    enlace.enviar(vel_retro, ang_v)
                else:
                    enlace.detener()
                    time.sleep(0.03)
                    frame_v = cam.capture_array()[:, :, :3]
                    objs_v, zonas_v = detector.detectar(frame_v, colores=COLORES_VALIDOS)
                    en_garra = esta_en_garra(
                        objs_v,
                        color_activo,
                        detector.cx_centro,
                        boca_y_min=verif_y_min,
                        boca_cx_tol=min(boca_cx_tol, 38),
                    )
                    intrusos = [
                        d
                        for d in objs_v
                        if d.color != color_activo
                        and d.bottom_y >= (verif_y_min - 4)
                        and abs(d.cx - detector.cx_centro) <= min(boca_cx_tol, 40)
                    ]
                    detalles = ", ".join(
                        f"{d.color}(cx={d.cx},by={d.bottom_y},A={int(d.area)})" for d in objs_v
                    )
                    print(
                        f"[FSM] VERIFICAR_AGARRE {color_activo}: en_garra={en_garra} intrusos={[d.color for d in intrusos]} dets=[{detalles}]"
                    )
                    cv2.imwrite(
                        "/tmp/uvm_verif.jpg",
                        detector.anotar_frame(
                            frame_v,
                            objs_v,
                            zonas_v,
                            estado="VERIFICAR_AGARRE",
                            y_abrir_frac=float(ctrl["y_abrir_frac"]),
                            pendientes=pendientes,
                        ),
                    )
                    if not en_garra and intrusos:
                        intr = intrusos[0]
                        en_su_propia_zona = esta_en_su_zona(intr, zonas_v) or (
                            enlace.color_piso() == intr.color.upper()
                        )
                        if intr.color in pendientes and not en_su_propia_zona:
                            print(
                                f"[FSM] Entro {intr.color} en lugar de {color_activo} (fuera de su zona) -> adoptando y entregando {intr.color}"
                            )
                            color_activo = intr.color
                            en_garra = True
                        else:
                            print(
                                f"[SEGURIDAD] Entro bloque intruso {intr.color} (en su zona o ya entregado) -> liberando garra"
                            )
                            esperar_garra(enlace, g_abierta, t_garra)
                            retroceder_recto(enlace, vel_retro, t_soltar_retro, lambda: corriendo)
                            esperar_garra(enlace, g_cerrada, t_garra)

                    if en_garra:
                        print(f"[FSM] AGARRE CONFIRMADO EN BOCA de {color_activo} -> ENTREGAR ({args.entrega})")
                        abortos_negro_color = 0
                        estado = "ENTREGAR"
                        t_estado = time.monotonic()
                        entrega_fase = "BUSCAR_ZONA"
                        t_fase_entrega = t_estado
                        t_ultima_zona = 0.0
                        ultima_ang_zona = 0.0
                        t_piso_confirmado = None
                        mapa_recalibrado_entrega = False
                        muestra_zona_centrada = None
                        ignorar_imu_entrega = False
                        reintentos_borde_entrega = 0
                        if zonas_v:
                            dir_busq_zona = -1.0 if zonas_v[0].cx > detector.cx_centro else 1.0
                        else:
                            dir_busq_zona = 1.0
                    else:
                        intentos_color += 1
                        print(f"[FSM] {color_activo} NO entro en boca de garra (intento {intentos_color})")
                        if intentos_color >= 2:
                            pendientes.remove(color_activo)
                            pendientes.append(color_activo)
                            evitar_color = color_activo
                            estado = "BUSCAR"
                            t_sin_ver = time.monotonic() - 0.8
                        else:
                            estado = "APROXIMAR"
                            t_sin_ver = time.monotonic()
                        t_estado = time.monotonic()

            elif estado == "ENTREGAR":
                if args.entrega == "zona_color":
                    color_obj = color_activo.upper()
                    entregados_color = max(
                        0, por_color - restantes_por_color.get(color_activo, por_color)
                    )
                    if entregados_color == 0:
                        t_push_extra = t_entrar_zona
                        vel_emp_actual = min(vel_entrega, 44)
                        vel_cerca_zona = min(vel_entrega, 54)
                        offset_cx_zona = 0
                    elif entregados_color in (1, 2):
                        t_push_extra = min(t_entrar_zona, 0.12)
                        vel_emp_actual = min(vel_entrega, 40)
                        vel_cerca_zona = min(vel_entrega, 48)
                        offset_cx_zona = 0
                    else:
                        t_push_extra = 0.06
                        vel_emp_actual = min(vel_entrega, 36)
                        vel_cerca_zona = min(vel_entrega, 44)
                        offset_cx_zona = 0

                    imu_ok = enlace.heading_valido() and (offset_mapa_yaw is not None)
                    rumbo_obj = (
                        wrap_180(RUMBO_ZONAS.get(color_activo, 0.0) + offset_mapa_yaw)
                        if offset_mapa_yaw is not None
                        else 0.0
                    )
                    err_yaw = wrap_180(rumbo_obj - enlace.heading()) if imu_ok else 0.0
                    barrido_libre_zona = (
                        entrega_fase == "BUSCAR_ZONA" and (ahora - t_fase_entrega) >= 3.6
                    )
                    if barrido_libre_zona:
                        ignorar_imu_entrega = True
                    rumbo_compatible = (
                        (not imu_ok) or ignorar_imu_entrega or (abs(err_yaw) <= 75.0)
                    )
                    zonas_c = [
                        z for z in zonas if z.color == color_activo and rumbo_compatible
                    ]

                    # Re-sincronizacion visual si en BUSCAR_ZONA ve de frente una esquina clara y completa
                    if entrega_fase == "BUSCAR_ZONA" and enlace.heading_valido():
                        for z_ref in zonas:
                            if (
                                z_ref.color in RUMBO_ZONAS
                                and z_ref.area >= 8500.0
                                and z_ref.bbox[1] < 240
                                and z_ref.bottom_y < 310
                                and z_ref.bbox[0] > 12
                                and (z_ref.bbox[0] + z_ref.bbox[2]) < (detector.ancho - 12)
                                and abs(z_ref.rumbo_deg) <= 18.0
                                and z_ref.color != (piso_actual or "").lower()
                            ):
                                off_vis = wrap_180(
                                    (enlace.heading() - z_ref.rumbo_deg) - RUMBO_ZONAS[z_ref.color]
                                )
                                if (
                                    offset_mapa_yaw is None
                                    or abs(wrap_180(off_vis - offset_mapa_yaw)) > 28.0
                                ):
                                    ant_v = offset_mapa_yaw if offset_mapa_yaw is not None else 0.0
                                    offset_mapa_yaw = off_vis
                                    imu_ok = True
                                    rumbo_obj = wrap_180(
                                        RUMBO_ZONAS.get(color_activo, 0.0) + offset_mapa_yaw
                                    )
                                    err_yaw = wrap_180(rumbo_obj - enlace.heading())
                                    rumbo_compatible = barrido_libre_zona or (abs(err_yaw) <= 75.0)
                                    zonas_c = [
                                        z
                                        for z in zonas
                                        if z.color == color_activo and rumbo_compatible
                                    ]
                                    print(
                                        f"[MAPA] Re-sincronizado por vista frontal ZONA:{z_ref.color}: {ant_v:+.1f} -> {offset_mapa_yaw:+.1f} deg"
                                    )
                                break

                    otra_zona_enfrente = any(
                        z.color != color_activo
                        and z.area >= 6000.0
                        and abs(z.cx - detector.cx_centro) <= 180
                        for z in zonas
                    )
                    zonas_piso_enfrente = (
                        [
                            z
                            for z in zonas
                            if z.color == piso_actual.lower() and z.bottom_y >= 230
                        ]
                        if piso_actual in COLORES_PISO_VALIDOS
                        else []
                    )
                    entrando_zona_equivocada = bool(
                        piso_actual in COLORES_PISO_VALIDOS
                        and piso_actual != color_obj
                        and not zonas_c
                        and zonas_piso_enfrente
                    )

                    if (
                        zonas_c
                        and enlace.heading_valido()
                        and abs(zonas_c[0].rumbo_deg) <= 15.0
                    ):
                        muestra_zona_centrada = (
                            enlace.heading(),
                            zonas_c[0].rumbo_deg,
                            ahora,
                        )

                    def recalibrar_mapa_confirmado() -> None:
                        nonlocal offset_mapa_yaw, mapa_cal_borde, mapa_recalibrado_entrega
                        if (
                            mapa_recalibrado_entrega
                            or not enlace.heading_valido()
                            or color_activo not in RUMBO_ZONAS
                        ):
                            return
                        par_yaw_rumbo: tuple[float, float] | None = None
                        if zonas_c and abs(zonas_c[0].rumbo_deg) <= 15.0:
                            par_yaw_rumbo = (enlace.heading(), zonas_c[0].rumbo_deg)
                        elif (
                            muestra_zona_centrada is not None
                            and (ahora - muestra_zona_centrada[2]) <= 1.5
                        ):
                            par_yaw_rumbo = (
                                muestra_zona_centrada[0],
                                muestra_zona_centrada[1],
                            )
                        if par_yaw_rumbo is None:
                            return
                        yaw_ref, rumbo_z_ref = par_yaw_rumbo
                        nuevo_off = wrap_180((yaw_ref - rumbo_z_ref) - RUMBO_ZONAS[color_activo])
                        if offset_mapa_yaw is None:
                            offset_mapa_yaw = nuevo_off
                            mapa_cal_borde = False
                            print(
                                f"[MAPA] Calibrado en entrega {color_obj}: offset={offset_mapa_yaw:+.1f} deg"
                            )
                        else:
                            alpha = 0.55 if mapa_cal_borde else 0.35
                            delta_off = wrap_180(nuevo_off - offset_mapa_yaw)
                            ant_off = offset_mapa_yaw
                            offset_mapa_yaw = wrap_180(offset_mapa_yaw + alpha * delta_off)
                            mapa_cal_borde = False
                            print(
                                f"[MAPA] Re-calibrado en {color_obj}: offset {ant_off:+.1f} -> {offset_mapa_yaw:+.1f} deg (delta={delta_off:+.1f})"
                            )
                        mapa_recalibrado_entrega = True

                    if entrega_fase == "BUSCAR_ZONA":
                        tol_cx_z = 55 if reintentos_borde_entrega >= 1 else 115
                        z_centrada = bool(
                            zonas_c and abs(zonas_c[0].cx - detector.cx_centro) <= tol_cx_z
                        )
                        if zonas_c and not z_centrada:
                            # Ve la punta de su esquina en un borde: seguir girando hacia ella para centrarla
                            dir_busq_zona = -1.0 if zonas_c[0].cx > detector.cx_centro else 1.0
                        elif barrido_libre_zona:
                            dir_busq_zona = 1.0
                        elif imu_ok:
                            dir_busq_zona = 1.0 if err_yaw >= 0.0 else -1.0

                        if z_centrada:
                            z = zonas_c[0]
                            entrega_fase = "APROX_ZONA"
                            t_fase_entrega = ahora
                            t_ultima_zona = ahora
                            print(
                                f"[FSM] Zona {color_activo} centrada (cx={z.cx}, by={z.bottom_y}, A={int(z.area)}, err_yaw={err_yaw:+.1f}) -> APROX_ZONA"
                            )
                        elif (
                            not zonas_c
                            and not barrido_libre_zona
                            and imu_ok
                            and abs(err_yaw) <= 20.0
                            and not otra_zona_enfrente
                        ):
                            entrega_fase = "APROX_ZONA"
                            t_fase_entrega = ahora
                            t_ultima_zona = ahora
                            print(
                                f"[FSM] Rumbo IMU alineado a zona {color_activo} (err_yaw={err_yaw:+.1f}) -> APROX_ZONA"
                            )
                        elif (ahora - t_estado) >= t_entrega_timeout:
                            enlace.detener()
                            cv2.imwrite(
                                "/tmp/uvm_zona_timeout.jpg",
                                detector.anotar_frame(
                                    frame,
                                    objetos,
                                    zonas,
                                    estado="ENTREGAR:TIMEOUT",
                                    y_abrir_frac=float(ctrl["y_abrir_frac"]),
                                    pendientes=pendientes,
                                ),
                            )
                            print(
                                f"[WARN] Zona {color_activo} no encontrada tras {t_entrega_timeout:.0f}s; deteniendo sin soltar para evitar penalizacion"
                            )
                            corriendo = False
                        else:
                            ciclo = (ahora - t_fase_entrega) % 0.90
                            if ciclo < 0.45:
                                enlace.enviar(70, dir_busq_zona * ang_max)
                            else:
                                enlace.enviar(-70, -dir_busq_zona * ang_max)

                    elif entrega_fase == "APROX_ZONA":
                        if piso_actual == "NEGRO" or negro_cam:
                            enlace.detener()
                            if piso_actual == color_obj or t_piso_confirmado is not None:
                                print(
                                    f"[SEGURIDAD] Borde negro tras confirmar {color_obj} -> SOLTAR seguro"
                                )
                                entrega_fase = "SOLTAR"
                            else:
                                lado_n = detector.ultimo_lado_negro() if hasattr(detector, "ultimo_lado_negro") else 0
                                ang_esc = -16.0 * lado_n
                                reintentos_borde_entrega += 1
                                print(
                                    f"[SEGURIDAD] Borde negro antes de entrar a {color_obj} (piso={piso_actual}, lado={lado_n:+d}) -> retroceder y re-centrar"
                                )
                                retroceder_recto(enlace, vel_retro, 0.8, lambda: corriendo, angulo=ang_esc)
                                entrega_fase = "BUSCAR_ZONA"
                                t_fase_entrega = time.monotonic()
                        elif piso_actual == color_obj:
                            t_piso_confirmado = ahora
                            recalibrar_mapa_confirmado()
                            if t_push_extra <= 0.02:
                                enlace.detener()
                                entrega_fase = "SOLTAR"
                            else:
                                entrega_fase = "EMPUJAR_ZONA"
                                t_fase_entrega = ahora
                                enlace.enviar(vel_emp_actual, 0.0)
                                print(
                                    f"[FSM] TCS3472 confirmo {color_obj} (#{entregados_color + 1}) -> avanzar {t_push_extra:.2f}s adentro"
                                )
                        elif entrando_zona_equivocada:
                            if (
                                enlace.heading_valido()
                                and abs(zonas_piso_enfrente[0].rumbo_deg) <= 22.0
                            ):
                                offset_mapa_yaw = wrap_180(
                                    (enlace.heading() - zonas_piso_enfrente[0].rumbo_deg)
                                    - RUMBO_ZONAS[piso_actual.lower()]
                                )
                            print(
                                f"[WARN] Entro de frente a zona equivocada ({piso_actual} != {color_obj}) -> retroceder y girar"
                            )
                            retroceder_recto(enlace, vel_retro, 0.65, lambda: corriendo)
                            entrega_fase = "BUSCAR_ZONA"
                            t_fase_entrega = time.monotonic()
                        elif (
                            zonas_c
                            and zonas_c[0].bottom_y >= int(0.95 * detector.alto)
                            and zonas_c[0].area >= area_zona_entrega
                        ):
                            entrega_fase = "EMPUJAR_ZONA"
                            t_fase_entrega = ahora
                            t_piso_confirmado = None
                            print(
                                f"[FSM] Zona {color_activo} en base de camara (piso={piso_actual}) -> EMPUJAR_ZONA"
                            )
                        elif zonas_c:
                            z = zonas_c[0]
                            t_ultima_zona = ahora
                            dir_busq_zona = -1.0 if z.cx > detector.cx_centro else 1.0
                            cx_obj_z = z.cx + (offset_cx_zona if z.bbox[2] >= 200 else 0)
                            err_x = cx_obj_z - detector.cx_centro
                            ang = max(-ang_max, min(ang_max, -kp_zona * err_x))
                            ultima_ang_zona = ang
                            if abs(err_x) > 95:
                                vel_z = vel_aprox_fina
                            elif z.bottom_y >= 245:
                                vel_z = vel_cerca_zona
                            else:
                                vel_z = vel_entrega
                            enlace.enviar(vel_z, ang)
                        elif (
                            imu_ok
                            and abs(err_yaw) <= 25.0
                            and not otra_zona_enfrente
                            and (ahora - t_ultima_zona) < 1.5
                        ):
                            ang = max(-ang_max, min(ang_max, 0.6 * err_yaw))
                            enlace.enviar(vel_aprox_fina, ang)
                        elif (ahora - t_ultima_zona) < 0.5:
                            enlace.enviar(vel_aprox_fina, ultima_ang_zona)
                        else:
                            entrega_fase = "BUSCAR_ZONA"
                            t_fase_entrega = ahora

                    elif entrega_fase == "EMPUJAR_ZONA":
                        if piso_actual == "NEGRO" or negro_cam:
                            enlace.detener()
                            if piso_actual == color_obj or t_piso_confirmado is not None:
                                print(
                                    f"[SEGURIDAD] Borde negro en EMPUJAR_ZONA tras confirmar {color_obj} -> SOLTAR"
                                )
                                entrega_fase = "SOLTAR"
                            else:
                                lado_n = detector.ultimo_lado_negro() if hasattr(detector, "ultimo_lado_negro") else 0
                                ang_esc = -16.0 * lado_n
                                reintentos_borde_entrega += 1
                                print(
                                    f"[SEGURIDAD] Borde negro lateral sin confirmar {color_obj} (lado={lado_n:+d}) -> retroceder y re-centrar"
                                )
                                retroceder_recto(enlace, vel_retro, 0.8, lambda: corriendo, angulo=ang_esc)
                                entrega_fase = "BUSCAR_ZONA"
                                t_fase_entrega = time.monotonic()
                        elif t_piso_confirmado is None and entrando_zona_equivocada:
                            print(
                                f"[WARN] Abortando suelta: frente a zona equivocada ({piso_actual} != {color_obj})"
                            )
                            retroceder_recto(enlace, vel_retro, 0.6, lambda: corriendo)
                            entrega_fase = "BUSCAR_ZONA"
                            t_fase_entrega = time.monotonic()
                        elif piso_actual == color_obj or t_piso_confirmado is not None:
                            if t_piso_confirmado is None:
                                t_piso_confirmado = ahora
                                recalibrar_mapa_confirmado()
                                print(
                                    f"[FSM] Sensor de color confirmo piso={piso_actual} (#{entregados_color + 1}) -> avanzar {t_push_extra:.2f}s adentro"
                                )
                            if (ahora - t_piso_confirmado) >= t_push_extra:
                                enlace.detener()
                                entrega_fase = "SOLTAR"
                            else:
                                if zonas_c:
                                    cx_obj_z = zonas_c[0].cx + (
                                        offset_cx_zona if zonas_c[0].bbox[2] >= 200 else 0
                                    )
                                    err_x = cx_obj_z - detector.cx_centro
                                    ang_emp = max(-10.0, min(10.0, -kp_zona * err_x))
                                    enlace.enviar(vel_emp_actual, ang_emp)
                                else:
                                    enlace.enviar(vel_emp_actual, 0.0)
                        elif (ahora - t_fase_entrega) < 6.0:
                            if zonas_c:
                                cx_obj_z = zonas_c[0].cx + (
                                    offset_cx_zona if zonas_c[0].bbox[2] >= 200 else 0
                                )
                                err_x = cx_obj_z - detector.cx_centro
                                ang_emp = max(-14.0, min(14.0, -kp_zona * err_x))
                                enlace.enviar(vel_emp_actual, ang_emp)
                            else:
                                enlace.enviar(vel_emp_actual, 0.0)
                        else:
                            print(
                                f"[WARN] Timeout EMPUJAR_ZONA sin confirmacion TCS3472 (piso={piso_actual}) -> BUSCAR_ZONA"
                            )
                            enlace.detener()
                            entrega_fase = "BUSCAR_ZONA"
                            t_fase_entrega = ahora

                    if entrega_fase == "SOLTAR":
                        enlace.detener()
                        cv2.imwrite(
                            "/tmp/uvm_entrega.jpg",
                            detector.anotar_frame(
                                frame,
                                objetos,
                                zonas,
                                objetivo=zonas_c[0] if zonas_c else None,
                                estado="ENTREGAR:SOLTAR",
                                y_abrir_frac=float(ctrl["y_abrir_frac"]),
                                pendientes=pendientes,
                            ),
                        )
                        esperar_garra(enlace, g_abierta, t_garra)
                        retroceder_recto(enlace, vel_retro, t_soltar_retro, lambda: corriendo)
                        # Verifica que el carrete salio de la boca antes de cerrar la garra
                        time.sleep(0.03)
                        frame_s = cam.capture_array()[:, :, :3]
                        objs_s, _ = detector.detectar(frame_s, colores=(color_activo,))
                        if esta_en_garra(
                            objs_s,
                            color_activo,
                            detector.cx_centro,
                            boca_y_min=verif_y_min - 8,
                            boca_cx_tol=min(boca_cx_tol, 42),
                        ):
                            print(
                                f"[WARN] {color_activo} seguia en boca tras soltar -> retroceso extra con garra abierta"
                            )
                            retroceder_recto(enlace, vel_retro, 0.35, lambda: corriendo)
                        esperar_garra(enlace, g_cerrada, t_garra)
                        recolectados.append(color_activo)
                        restantes_por_color[color_activo] = max(
                            0, restantes_por_color.get(color_activo, 1) - 1
                        )
                        if restantes_por_color[color_activo] <= 0 and color_activo in pendientes:
                            pendientes.remove(color_activo)
                        print(
                            f"[OK] Entregado {color_activo} en zona (IMU={enlace.heading():.1f} deg, piso={piso_actual}). Restantes={restantes_por_color}"
                        )
                        if pendientes:
                            yaw_inicio_vuelta = enlace.heading()
                            estado = "VOLVER_CENTRO"
                            t_estado = time.monotonic()
                else:
                    # soltar_en_sitio: valida el agarre de cada uno de los 4 colores
                    enlace.detener()
                    esperar_garra(enlace, g_abierta, t_garra)
                    t_ret = time.monotonic()
                    while corriendo and (time.monotonic() - t_ret) < t_soltar_retro:
                        enlace.enviar(vel_retro, 0.0)
                        time.sleep(0.03)
                    enlace.detener()
                    esperar_garra(enlace, g_cerrada, t_garra)
                    recolectados.append(color_activo)
                    pendientes.remove(color_activo)
                    print(f"[OK] Recolectado {color_activo} ({len(recolectados)}/{len(colores)}).")
                    estado = "BUSCAR"
                    t_sin_ver = time.monotonic()

            elif estado == "VOLVER_CENTRO":
                dt = ahora - t_estado
                imu_ok = enlace.heading_valido() and (offset_mapa_yaw is not None)
                rumbo_centro = (
                    wrap_180(RUMBO_ZONAS.get(color_activo or "rojo", 0.0) + offset_mapa_yaw + 180.0)
                    if offset_mapa_yaw is not None
                    else 0.0
                )
                err_centro = wrap_180(rumbo_centro - enlace.heading()) if imu_ok else 0.0
                dir_vuelta = 1.0 if err_centro >= 0.0 else -1.0
                dyaw_fallback = abs(enlace.heading() - yaw_inicio_vuelta) if enlace.heading_valido() else 0.0

                # Si ya giro >= 130 deg hacia el diamante y ve un carrete disponible enfrente, enganchar de inmediato
                ya_miro_diamante = (imu_ok and abs(err_centro) <= 50.0) or (
                    not imu_ok and dyaw_fallback >= 130.0
                )
                det_temprano = None
                if dt >= 1.5 and ya_miro_diamante:
                    objs_disp_v = [
                        d
                        for d in objetos
                        if not esta_en_su_zona(d, zonas)
                        and d.bottom_y <= 305
                        and abs(d.cx - detector.cx_centro) <= 190
                    ]
                    det_temprano = elegir_objetivo(
                        objs_disp_v,
                        pendientes,
                        cx_centro=detector.cx_centro,
                        todos_objetos=objs_disp_v,
                        yaw_actual=enlace.heading() if enlace.heading_valido() else None,
                        offset_mapa_yaw=offset_mapa_yaw,
                    )

                listo = (
                    det_temprano is not None
                    or (imu_ok and abs(err_centro) <= 35.0)
                    or (not imu_ok and dyaw_fallback >= giro_volver_deg)
                    or (not enlace.heading_valido() and dt >= 3.2)
                    or dt >= t_volver_max
                )
                if not listo:
                    ciclo_v = dt % 0.90
                    if ciclo_v < 0.45:
                        enlace.enviar(-70, -dir_vuelta * ang_max)
                    else:
                        enlace.enviar(70, dir_vuelta * ang_max)
                elif det_temprano is not None:
                    enlace.detener()
                    color_activo = det_temprano.color
                    evitar_color = None
                    ultimo_cx = det_temprano.cx
                    ultimo_by = det_temprano.bottom_y
                    intentos_color = 0
                    estado = "APROXIMAR"
                    t_estado = ahora
                    t_sin_ver = ahora
                    objetivo = det_temprano
                    print(
                        f"[FSM] Vuelta rapida -> objetivo directo {color_activo} (cx={det_temprano.cx}, by={det_temprano.bottom_y}, err_centro={err_centro:+.1f})"
                    )
                else:
                    t_av = time.monotonic()
                    while corriendo and (time.monotonic() - t_av) < 0.28:
                        if enlace.color_piso() == "NEGRO":
                            break
                        enlace.enviar(vel_aprox, 0.0)
                        time.sleep(0.02)
                    enlace.detener()
                    print(
                        f"[FSM] Vuelta al centro completada (err_centro={err_centro:+.1f} deg) -> BUSCAR"
                    )
                    estado = "BUSCAR"
                    t_estado = time.monotonic()
                    t_sin_ver = t_estado

            vis = detector.anotar_frame(
                frame,
                objetos,
                zonas,
                objetivo=objetivo,
                estado=estado,
                y_abrir_frac=float(ctrl["y_abrir_frac"]),
                pendientes=pendientes,
            )
            t_vis = time.monotonic() - t_inicio_ronda
            mins_v = int(t_vis // 60)
            secs_v = t_vis % 60.0
            total_obj = por_color * len(colores)
            cv2.putText(
                vis,
                f"{mins_v:02d}:{secs_v:04.1f} | {len(recolectados)}/{total_obj}",
                (detector.ancho - 150, 18),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 230, 255),
                1,
            )
            web.actualizar_estado(
                iniciada=True,
                transcurrido_s=t_vis,
                tiempo_max_s=tiempo_max,
                estado=estado,
                entregados=len(recolectados),
                total=total_obj,
            )
            web.publicar(vis)
            if grabador is not None:
                grabador.write(vis)
            time.sleep(0.005)

        dur_ronda = time.monotonic() - t_inicio_ronda
        print(
            f"[FIN] Recoleccion terminada en {dur_ronda:.2f}s ({dur_ronda / 60.0:.2f} min) | Entregados: {len(recolectados)}/{por_color * len(colores)} -> {recolectados}"
        )
    finally:
        if grabador is not None:
            grabador.release()
            print(f"[VIDEO] Grabacion guardada en {args.grabar}")
        if hasattr(detector, "cerrar"):
            detector.cerrar()
        enlace.cerrar()
        web.cerrar()
        cam.stop()


def parsear_args():
    parser = argparse.ArgumentParser(description="Prueba OpenCV de recoleccion de 4 objetos")
    parser.add_argument(
        "--modo",
        choices=("solo_vision", "garra_test", "recoleccion"),
        default="solo_vision",
    )
    parser.add_argument(
        "--colores",
        default="rojo,verde,azul,amarillo",
        help="Lista separada por comas de colores a recolectar",
    )
    parser.add_argument(
        "--por-color",
        type=int,
        default=4,
        help="Cantidad de carretes a recolectar por cada color (UVM oficial: 4)",
    )
    parser.add_argument(
        "--config",
        default=str(DIR_ACTUAL / "hsv_uvm.json"),
        help="Ruta al archivo JSON de calibracion HSV y control",
    )
    parser.add_argument(
        "--detector",
        choices=("opencv", "hailo"),
        default="opencv",
        help="Detector de objetos: opencv (HSV) o hailo (.hef en Hailo-8)",
    )
    parser.add_argument(
        "--hef",
        default=str(DIR_ACTUAL / "red_objetos" / "objetos_v0.hef"),
        help="Ruta al modelo .hef de Hailo-8",
    )
    parser.add_argument(
        "--conf",
        type=float,
        default=0.55,
        help="Umbral minimo de confianza para --detector hailo",
    )
    parser.add_argument("--puerto-pico", default="/dev/ttyACM0")
    parser.add_argument("--puerto-web", type=int, default=8085)
    parser.add_argument(
        "--entrega",
        choices=("soltar_en_sitio", "zona_color"),
        default="soltar_en_sitio",
    )
    parser.add_argument("--auto", action="store_true", help="Omitir espera del boton GP21")
    parser.add_argument("--sin-bloqueo-ae", action="store_true")
    parser.add_argument("--guardar-muestra", default="")
    parser.add_argument("--grabar", default="", help="Ruta MP4 para grabar el video anotado")
    parser.add_argument(
        "--tiempo-max",
        type=float,
        default=295.0,
        help="Tiempo maximo de ronda en segundos antes de parada limpia (0 = sin limite)",
    )
    parser.add_argument("--segundos", type=float, default=0.0)
    return parser.parse_args()


def main():
    args = parsear_args()
    cfg = cargar_config_hsv(args.config)
    colores = tuple(
        c.strip().lower()
        for c in args.colores.split(",")
        if c.strip().lower() in COLORES_VALIDOS
    )
    if not colores:
        print("[-] Sin colores validos.", file=sys.stderr)
        sys.exit(2)

    if args.modo == "solo_vision":
        ejecutar_solo_vision(args, cfg, colores)
    elif args.modo == "garra_test":
        ejecutar_garra_test(args, cfg)
    else:
        ejecutar_recoleccion(args, cfg, colores)


if __name__ == "__main__":
    main()
