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
        self._corriendo = True
        self._srv: ThreadingHTTPServer | None = None
        self._hilo: threading.Thread | None = None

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
                    "<button id='btnStop' onclick='parar()' style='background:#dc2626;color:#fff;"
                    "border:none;border-radius:8px;padding:12px 24px;font-size:18px;font-weight:700;"
                    "cursor:pointer'>PARADA DE EMERGENCIA (STOP)</button>"
                    "<span id='estadoStop' style='color:#aaa'></span></div>"
                    "<img src='/stream.mjpg' style='max-width:100%;border:1px solid #444;border-radius:6px'/>"
                    "<script>"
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


def elegir_objetivo(
    objetos: list[DeteccionColor],
    pendientes: list[str],
    evitar: str | None = None,
    cx_centro: float = 320.0,
) -> DeteccionColor | None:
    cands = [d for d in objetos if d.color in pendientes and d.color != evitar]
    if not cands and evitar is None:
        cands = [d for d in objetos if d.color in pendientes]
    if not cands:
        return None
    return max(cands, key=lambda d: d.bottom_y - 0.55 * abs(d.cx - cx_centro))


def retroceder_recto(enlace: EnlaceUVM, vel_retro: int, duracion_s: float, activo=lambda: True) -> None:
    t0 = time.monotonic()
    while activo() and (time.monotonic() - t0) < duracion_s:
        enlace.enviar(vel_retro, 0.0)
        time.sleep(0.03)
    enlace.detener()


def esta_en_su_zona(det: DeteccionColor, zonas: list[DeteccionColor]) -> bool:
    for z in zonas:
        if z.color != det.color:
            continue
        zx, zy, zw, zh = z.bbox
        if zx <= det.cx <= (zx + zw) and zy <= det.bottom_y <= (zy + zh + 10):
            return True
    return False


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
    restantes_por_color = {c: por_color for c in colores}
    pendientes = list(colores)
    recolectados: list[str] = []
    estado = "BUSCAR"
    t_estado = time.monotonic()
    t_sin_ver = time.monotonic()
    color_activo: str | None = None
    evitar_color: str | None = None
    ultimo_cx = detector.ancho // 2
    ultimo_by = y_abrir_px
    reencare_dir = 1.0
    intentos_color = 0
    t_asentar_inicio: float | None = None
    entrega_fase = "BUSCAR_ZONA"
    t_fase_entrega = 0.0
    t_ultima_zona = 0.0
    ultima_ang_zona = 0.0
    yaw_inicio_vuelta = 0.0
    dir_busq_zona = 1.0
    t_piso_confirmado: float | None = None
    offset_mapa_yaw: float | None = None

    try:
        if not args.auto:
            if not esperar_boton_gp21(enlace):
                return
        else:
            print("[START] Arranque automatico (--auto).")

        enlace.fijar_cero()
        esperar_garra(enlace, g_cerrada, t_garra)

        while corriendo and pendientes:
            ahora = time.monotonic()
            frame = cam.capture_array()[:, :, :3]
            objetos, zonas = detector.detectar(frame, colores=tuple(pendientes))
            objetivo = None
            piso_actual = enlace.color_piso()
            en_esquina_visual = any(z.area >= 15000.0 for z in zonas)
            negro_cam = detector.borde_negro_cerca(frame) if estado == "ENTREGAR" else False

            # Auto-orienta el mapa de las 4 esquinas desde CUALQUIER posicion/borde de arranque
            if offset_mapa_yaw is None and enlace.heading_valido():
                for z_cal in zonas:
                    if z_cal.area >= 1800.0 and z_cal.color in RUMBO_ZONAS:
                        yaw_hacia_z = enlace.heading() - z_cal.rumbo_deg
                        offset_mapa_yaw = wrap_180(yaw_hacia_z - RUMBO_ZONAS[z_cal.color])
                        print(
                            f"[MAPA] Orientacion IMU auto-calibrada via ZONA:{z_cal.color} -> offset={offset_mapa_yaw:+.1f} deg"
                        )
                        break

            if estado in ("BUSCAR", "APROXIMAR", "ENTRAR_EN_GARRA") and (
                piso_actual == "NEGRO" and en_esquina_visual
            ):
                print(
                    f"[SEGURIDAD] Borde negro detectado en {estado} (piso={piso_actual}, cam={negro_cam}) -> retrocediendo"
                )
                retroceder_recto(enlace, vel_retro, 0.9, lambda: corriendo)
                if estado == "ENTRAR_EN_GARRA":
                    esperar_garra(enlace, g_cerrada, t_garra)
                estado = "BUSCAR"
                t_estado = time.monotonic()
                t_sin_ver = t_estado
                continue

            if estado == "BUSCAR":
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
                    print(f"[FSM] Objetivo encontrado: {color_activo} (by={det.bottom_y})")
                else:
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
                candidatos = [d for d in objetos if d.color == color_activo]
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
                candidatos = [d for d in objetos if d.color == color_activo]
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
                        candidatos = [d for d in objetos if d.color == color_activo]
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
                    candidatos = [d for d in objetos if d.color == color_activo]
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
                    objs_v, zonas_v = detector.detectar(frame_v, colores=(color_activo,))
                    en_garra = esta_en_garra(
                        objs_v,
                        color_activo,
                        detector.cx_centro,
                        boca_y_min=verif_y_min,
                        boca_cx_tol=min(boca_cx_tol, 38),
                    )
                    detalles = ", ".join(
                        f"(cx={d.cx},by={d.bottom_y},A={int(d.area)})" for d in objs_v
                    )
                    print(
                        f"[FSM] VERIFICAR_AGARRE {color_activo}: en_garra={en_garra} dets=[{detalles}]"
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
                    if en_garra:
                        print(f"[FSM] AGARRE CONFIRMADO EN BOCA de {color_activo} -> ENTREGAR ({args.entrega})")
                        estado = "ENTREGAR"
                        t_estado = time.monotonic()
                        entrega_fase = "BUSCAR_ZONA"
                        t_fase_entrega = t_estado
                        t_ultima_zona = 0.0
                        ultima_ang_zona = 0.0
                        t_piso_confirmado = None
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
                    imu_ok = enlace.heading_valido() and (offset_mapa_yaw is not None)
                    rumbo_obj = (
                        wrap_180(RUMBO_ZONAS.get(color_activo, 0.0) + offset_mapa_yaw)
                        if offset_mapa_yaw is not None
                        else 0.0
                    )
                    err_yaw = wrap_180(rumbo_obj - enlace.heading()) if imu_ok else 0.0
                    rumbo_compatible = (not imu_ok) or (abs(err_yaw) <= 75.0)
                    zonas_c = [
                        z for z in zonas if z.color == color_activo and rumbo_compatible
                    ]

                    if entrega_fase == "BUSCAR_ZONA":
                        if imu_ok:
                            dir_busq_zona = 1.0 if err_yaw >= 0.0 else -1.0
                        if zonas_c:
                            z = zonas_c[0]
                            entrega_fase = "APROX_ZONA"
                            t_fase_entrega = ahora
                            t_ultima_zona = ahora
                            print(
                                f"[FSM] Zona {color_activo} vista (cx={z.cx}, by={z.bottom_y}, A={int(z.area)}, err_yaw={err_yaw:+.1f}) -> APROX_ZONA"
                            )
                        elif imu_ok and abs(err_yaw) <= 22.0:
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
                        cerca_zona = bool(
                            zonas_c and zonas_c[0].bottom_y >= int(0.85 * detector.alto)
                        )
                        if piso_actual == "NEGRO" or negro_cam:
                            enlace.detener()
                            if piso_actual == color_obj or (
                                zonas_c and zonas_c[0].area >= 30000.0
                            ):
                                print(
                                    f"[SEGURIDAD] Borde negro en zona {color_activo} -> SOLTAR seguro"
                                )
                                entrega_fase = "SOLTAR"
                            else:
                                print(
                                    f"[SEGURIDAD] Borde negro en APROX_ZONA (piso={piso_actual}) -> retrocediendo"
                                )
                                retroceder_recto(enlace, vel_retro, 0.8, lambda: corriendo)
                                entrega_fase = "BUSCAR_ZONA"
                                t_fase_entrega = time.monotonic()
                        elif piso_actual == color_obj:
                            entrega_fase = "EMPUJAR_ZONA"
                            t_fase_entrega = ahora
                            t_piso_confirmado = ahora
                            print(
                                f"[FSM] TCS3472 confirmo entrada en {color_obj} -> EMPUJAR_ZONA"
                            )
                        elif cerca_zona and piso_actual in COLORES_PISO_VALIDOS and piso_actual != color_obj:
                            print(
                                f"[WARN] Sensor de piso detecto zona equivocada ({piso_actual} != {color_obj}) -> BUSCAR_ZONA"
                            )
                            retroceder_recto(enlace, vel_retro, 0.6, lambda: corriendo)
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
                            err_x = z.cx - detector.cx_centro
                            ang = max(-ang_max, min(ang_max, -kp_zona * err_x))
                            ultima_ang_zona = ang
                            vel_z = min(vel_entrega, 56) if z.bottom_y >= 260 else vel_entrega
                            enlace.enviar(vel_z, ang)
                        elif imu_ok and abs(err_yaw) <= 25.0 and (ahora - t_ultima_zona) < 1.5:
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
                            if t_piso_confirmado is not None or (
                                zonas_c and zonas_c[0].area >= 30000.0
                            ):
                                print(
                                    f"[SEGURIDAD] Borde negro en EMPUJAR_ZONA -> SOLTAR antes de linea negra"
                                )
                                entrega_fase = "SOLTAR"
                            else:
                                print(
                                    f"[SEGURIDAD] Borde negro sin confirmar zona -> retrocediendo"
                                )
                                retroceder_recto(enlace, vel_retro, 0.8, lambda: corriendo)
                                entrega_fase = "BUSCAR_ZONA"
                                t_fase_entrega = time.monotonic()
                        elif piso_actual in COLORES_PISO_VALIDOS and piso_actual != color_obj:
                            print(
                                f"[WARN] Abortando suelta: piso={piso_actual} != {color_obj}"
                            )
                            retroceder_recto(enlace, vel_retro, 0.6, lambda: corriendo)
                            entrega_fase = "BUSCAR_ZONA"
                            t_fase_entrega = time.monotonic()
                        elif piso_actual == color_obj:
                            if t_piso_confirmado is None:
                                t_piso_confirmado = ahora
                                print(f"[FSM] Sensor de color confirmo piso={piso_actual}!")
                            enlace.detener()
                            entrega_fase = "SOLTAR"
                        elif (ahora - t_fase_entrega) < 6.0:
                            vel_emp = min(vel_entrega, 48)
                            if zonas_c:
                                err_x = zonas_c[0].cx - detector.cx_centro
                                ang_emp = max(-14.0, min(14.0, -kp_zona * err_x))
                                enlace.enviar(vel_emp, ang_emp)
                            else:
                                enlace.enviar(vel_emp, 0.0)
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
                listo = (
                    (imu_ok and abs(err_centro) <= 35.0)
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
            web.publicar(vis)
            if grabador is not None:
                grabador.write(vis)
            time.sleep(0.005)

        print(f"[FIN] Recoleccion terminada. Recolectados: {recolectados}")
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
