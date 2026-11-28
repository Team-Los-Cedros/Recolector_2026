#!/usr/bin/env python3
"""Servidor web local para capturar el dataset UVM desde la Pi Camera.

No abre la Pico ni envia consignas a motor, direccion o garra. Sirve el video
de la camara y guarda el ultimo cuadro visible cuando el operador pulsa
"Capturar" o solicita una rafaga desde un navegador en la misma red local.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np
from picamera2 import Picamera2


SENSOR_COMPLETO = (2304, 1296)
LIMITE = b"--uvmframe"
# Margen para que el algoritmo automatico converja antes de congelarlo.
ESPERA_BLOQUEO_S = 2.5


def bloquear_exposicion(camara) -> dict:
    """Deja fijos exposicion, ganancia y balance de blancos, y los devuelve.

    Sin esto, dos fotos del mismo objeto con distinta exposicion entran al
    dataset como dos colores distintos: con cuatro clases que SON colores, el
    ajuste automatico es ruido etiquetado. Misma logica que la del script de
    linea de comandos en herramientas/capturar_dataset.py.
    """
    time.sleep(ESPERA_BLOQUEO_S)
    m = camara.capture_metadata()
    fijos = {
        "ExposureTime": m.get("ExposureTime"),
        "AnalogueGain": m.get("AnalogueGain"),
        "ColourGains": m.get("ColourGains"),
    }
    controles = {"AeEnable": False, "AwbEnable": False}
    if fijos["ExposureTime"]:
        controles["ExposureTime"] = fijos["ExposureTime"]
    if fijos["AnalogueGain"]:
        controles["AnalogueGain"] = fijos["AnalogueGain"]
    if fijos["ColourGains"]:
        controles["ColourGains"] = tuple(fijos["ColourGains"])
    camara.set_controls(controles)
    time.sleep(0.4)
    return fijos


class Capturador:
    def __init__(self, salida: Path, ancho: int, alto: int, calidad: int,
                 umbral_cambio: float = 0.0, ignorar_arriba: float = 0.35):
        self.salida = salida
        self.ancho = ancho
        self.alto = alto
        self.calidad = calidad
        self.umbral_cambio = umbral_cambio
        self.ignorar_arriba = min(max(ignorar_arriba, 0.0), 0.9)
        self._descartadas = 0
        self._mini_guardada = None
        self._lock = threading.Condition()
        self._jpeg: bytes | None = None
        self._secuencia = 0
        self._guardadas = 0
        self._corriendo = True
        self._error: str | None = None
        self._camara: Picamera2 | None = None
        self._manifest = salida / "capturas.csv"
        salida.mkdir(parents=True, exist_ok=False)
        with self._manifest.open("w", newline="", encoding="utf-8") as archivo:
            csv.writer(archivo).writerow(("archivo", "fecha_iso", "indice", "origen"))

    def _anotar_sesion(self, fijos: dict) -> None:
        """Deja constancia de con que ajustes se tomo la tanda.

        Sin esto no hay forma de saber, mirando el dataset meses despues, si
        dos tandas son comparables en color.
        """
        datos = {
            "fecha_iso": datetime.now().isoformat(timespec="seconds"),
            "salida_px": [self.ancho, self.alto],
            "sensor_px": list(SENSOR_COMPLETO),
            "calidad_jpg": self.calidad,
            "exposicion_bloqueada": {
                "ExposureTime": fijos.get("ExposureTime"),
                "AnalogueGain": fijos.get("AnalogueGain"),
                "ColourGains": list(fijos["ColourGains"])
                if fijos.get("ColourGains")
                else None,
            },
        }
        with self._lock:
            self._fijos = fijos
        (self.salida / "sesion.json").write_text(
            json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    @property
    def fijos(self):
        with self._lock:
            return getattr(self, "_fijos", None)

    @property
    def error(self):
        with self._lock:
            return self._error

    def iniciar(self):
        hilo = threading.Thread(target=self._bucle, name="camara_uvm", daemon=True)
        hilo.start()

    def _bucle(self):
        try:
            self._camara = Picamera2()
            config = self._camara.create_video_configuration(
                main={"size": (self.ancho, self.alto), "format": "RGB888"},
                raw={"size": SENSOR_COMPLETO},
                controls={"FrameDurationLimits": (66_666, 66_666)},
                buffer_count=2,
            )
            self._camara.configure(config)
            self._camara.start()
            fijos = bloquear_exposicion(self._camara)
            self._anotar_sesion(fijos)
            while self._corriendo:
                # OJO con el nombre del formato: picamera2 nombra los formatos
                # en orden empaquetado little-endian, asi que format="RGB888"
                # entrega un array en orden de canal **BGR**. Y cv2.imencode
                # espera justamente BGR, de modo que se codifica TAL CUAL.
                #
                # La version anterior hacia cvtColor(RGB2BGR) aqui, lo que
                # intercambiaba rojo y azul en todo el dataset. Con cuatro
                # clases que SON colores, eso no es un matiz: convertia cada
                # objeto rojo en azul y viceversa. Medido el 09-11-2026 contra
                # una referencia de rpicam-jpeg, correlando el mapa (R-B):
                # +0,2841 interpretando BGR contra -0,2841 interpretando RGB,
                # sobre 107 126 pixeles con separacion real rojo-azul.
                #
                # El script de linea de comandos ya lo tenia bien: usa PIL, que
                # espera RGB, y por eso alli si invierte con [:, :, ::-1].
                bgr = self._camara.capture_array("main")[:, :, :3]
                ok, buffer = cv2.imencode(
                    ".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), self.calidad]
                )
                if not ok:
                    continue
                with self._lock:
                    self._jpeg = buffer.tobytes()
                    self._secuencia += 1
                    self._lock.notify_all()
        except Exception as exc:
            with self._lock:
                self._error = "%s: %s" % (type(exc).__name__, exc)
                self._lock.notify_all()

    def esperar(self, vista: int, timeout: float = 5.0):
        with self._lock:
            if self._secuencia == vista and self._error is None:
                self._lock.wait(timeout)
            return self._jpeg, self._secuencia

    def _miniatura(self, jpeg: bytes):
        """Miniatura gris de la franja util, para comparar tomas baratamente.

        Solo la parte inferior del cuadro. La superior es el fondo del local
        —publico, sillas, otros robots— y se mueve sola: en la tanda del
        09-11-2026 fue lo que disparo la mayoria de las capturas mientras el
        robot seguia parado, que es exactamente el falso positivo que este
        filtro debe evitar. La franja de abajo solo cambia si se mueve la
        camara o los objetos, que es lo que nos interesa.
        """
        img = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        if img is None:
            return None
        desde = int(img.shape[0] * self.ignorar_arriba)
        return cv2.resize(img[desde:, :], (64, 36)).astype(np.int16)

    def guardar(self, origen: str):
        with self._lock:
            if self._jpeg is None:
                raise RuntimeError("La camara aun no entrego una imagen")
            datos = self._jpeg

        # Una rafaga sobre una escena quieta produce tomas redundantes: no
        # anaden informacion, inflan el recuento, y si caen repartidas entre
        # entrenamiento y validacion inflan tambien la metrica. Medido el
        # 09-11-2026 en la primera tanda real: 51 de 76 imagenes (67 %) eran
        # casi identicas a la anterior. Las capturas manuales nunca se
        # descartan: si el operador pulsa el boton, es que quiere esa toma.
        if origen == "rafaga" and self.umbral_cambio > 0:
            mini = self._miniatura(datos)
            with self._lock:
                previa = self._mini_guardada
            if mini is not None and previa is not None:
                if float(np.abs(mini - previa).mean()) < self.umbral_cambio:
                    with self._lock:
                        self._descartadas += 1
                    return None
            with self._lock:
                self._mini_guardada = mini
        else:
            mini = self._miniatura(datos)
            with self._lock:
                self._mini_guardada = mini

        with self._lock:
            self._guardadas += 1
            indice = self._guardadas
        nombre = "uvm_%05d.jpg" % indice
        (self.salida / nombre).write_bytes(datos)
        with self._manifest.open("a", newline="", encoding="utf-8") as archivo:
            csv.writer(archivo).writerow((
                nombre, datetime.now().isoformat(timespec="seconds"), indice, origen
            ))
        return nombre, indice

    def rafaga(self, cantidad: int, intervalo: float):
        def trabajo():
            try:
                for _ in range(cantidad):
                    self.guardar("rafaga")
                    time.sleep(intervalo)
                print("[DATASET] rafaga terminada: %d guardadas, %d descartadas "
                      "por repetidas" % (self._guardadas, self._descartadas))
            except Exception as exc:
                with self._lock:
                    self._error = "%s: %s" % (type(exc).__name__, exc)
        threading.Thread(target=trabajo, name="rafaga_uvm", daemon=True).start()

    def estado(self):
        with self._lock:
            return {
                "guardadas": self._guardadas,
                "error": self._error,
                "salida": str(self.salida),
                "resolucion": [self.ancho, self.alto],
            }

    def parar(self):
        self._corriendo = False
        if self._camara is not None:
            try:
                self._camara.stop()
            except Exception:
                pass


PAGINA = b"""<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>
<title>Dataset UVM</title><style>body{margin:0;background:#111;color:#eee;font:16px system-ui}header{padding:12px;background:#222;position:sticky;top:0}button,input{font:inherit;padding:8px;margin:3px}button{background:#39c;color:#fff;border:0;border-radius:4px}img{display:block;width:100%;height:auto}</style>
<header><b>Captura dataset UVM</b><br><span id=e>conectando...</span><br>
<button onclick='cap()'>Capturar una foto</button>
<label>Rafaga <input id=n type=number value=20 min=1 max=500 style='width:5em'> fotos</label>
<label>cada <input id=i type=number value=1 step=.1 min=.1 style='width:5em'> s</label>
<button onclick='raf()'>Iniciar rafaga</button></header><img src='/stream.mjpg'>
<script>async function req(u){return (await fetch(u,{method:'POST'})).json()}async function cap(){await req('/capturar')}async function raf(){await req('/rafaga?cantidad='+n.value+'&intervalo='+i.value)}async function st(){let x=await (await fetch('/estado')).json();e.textContent='Fotos: '+x.guardadas+' | '+x.resolucion.join('x')+(x.error?' | ERROR: '+x.error:'')}setInterval(st,700);st()</script>"""


def manejador(capturador: Capturador):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def respuesta(self, codigo, tipo, datos):
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(datos)

        def do_GET(self):
            ruta = urlparse(self.path).path
            if ruta == "/":
                self.respuesta(200, "text/html; charset=utf-8", PAGINA)
            elif ruta == "/estado":
                self.respuesta(200, "application/json", json.dumps(capturador.estado()).encode())
            elif ruta == "/stream.mjpg":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=uvmframe")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                vista = -1
                try:
                    while True:
                        datos, vista = capturador.esperar(vista)
                        if not datos:
                            continue
                        self.wfile.write(LIMITE + b"\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(datos)).encode() + b"\r\n\r\n" + datos + b"\r\n")
                except (BrokenPipeError, ConnectionResetError):
                    pass
            else:
                self.respuesta(404, "text/plain", b"No encontrado")

        def do_POST(self):
            datos = urlparse(self.path)
            try:
                if datos.path == "/capturar":
                    nombre, _ = capturador.guardar("manual")
                    cuerpo = json.dumps({"ok": True, "archivo": nombre}).encode()
                elif datos.path == "/rafaga":
                    consulta = parse_qs(datos.query)
                    cantidad = max(1, min(500, int(consulta.get("cantidad", ["20"])[0])))
                    intervalo = max(0.1, float(consulta.get("intervalo", ["1"])[0]))
                    capturador.rafaga(cantidad, intervalo)
                    cuerpo = json.dumps({"ok": True, "cantidad": cantidad}).encode()
                else:
                    self.respuesta(404, "application/json", b'{"ok":false}')
                    return
                self.respuesta(200, "application/json", cuerpo)
            except (ValueError, RuntimeError) as exc:
                self.respuesta(400, "application/json", json.dumps({"ok": False, "error": str(exc)}).encode())
    return Handler


def main():
    parser = argparse.ArgumentParser(description="Servidor web de dataset UVM")
    parser.add_argument("--salida", type=Path, default=None)
    parser.add_argument("--puerto", type=int, default=8081)
    parser.add_argument("--ancho", type=int, default=1280)
    parser.add_argument("--alto", type=int, default=720)
    parser.add_argument("--calidad", type=int, default=95)
    parser.add_argument(
        "--umbral-cambio", type=float, default=6.0,
        help="En rafaga, descarta la toma si cambio menos que esto respecto "
             "de la ultima GUARDADA. 0 desactiva el filtro.")
    parser.add_argument(
        "--ignorar-arriba", type=float, default=0.35,
        help="Fraccion superior del cuadro que el filtro NO mira, por ser "
             "fondo del local (publico, sillas). 0 mira el cuadro entero.")
    args = parser.parse_args()
    salida = args.salida or (Path.home() / "dataset_uvm" / datetime.now().strftime("%Y%m%d_%H%M%S"))
    capturador = Capturador(salida.expanduser(), args.ancho, args.alto,
                            args.calidad, args.umbral_cambio,
                            args.ignorar_arriba)
    capturador.iniciar()
    servidor = ThreadingHTTPServer(("0.0.0.0", args.puerto), manejador(capturador))
    print("[DATASET] Abre http://IP_DE_LA_PI:%d/" % args.puerto)
    print("[DATASET] Sesion: %s" % salida)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\n[DATASET] Cerrando servidor.")
    finally:
        capturador.parar()
        servidor.server_close()


if __name__ == "__main__":
    main()
