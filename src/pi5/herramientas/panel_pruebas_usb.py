#!/usr/bin/env python3
"""Panel local en tiempo real: Webcam USB + Camara Pi 5 + Boton de Emergencia."""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import urllib.request


LIMITE_MJPEG = b"--usbcamframe"
SSH_KEY = str(Path.home() / ".ssh" / "id_ed25519_wro")


class LectorWebcamFFmpeg:
    """Captura MJPEG desde DirectShow via ffmpeg.exe sin dependencias externas."""

    def __init__(self, dispositivo: str = "1080P Web Camera"):
        self.dispositivo = dispositivo
        self._lock = threading.Condition()
        self._jpeg: bytes | None = None
        self._error: str | None = None
        self._corriendo = True
        self._proc: subprocess.Popen | None = None
        self._hilo: threading.Thread | None = None

    def iniciar(self):
        self._hilo = threading.Thread(target=self._bucle, daemon=True)
        self._hilo.start()

    def ultimo_jpeg(self) -> bytes | None:
        with self._lock:
            return self._jpeg

    def esperar_jpeg(self, timeout: float = 0.5) -> bytes | None:
        with self._lock:
            self._lock.wait(timeout=timeout)
            return self._jpeg

    def _bucle(self):
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "dshow",
            "-video_size",
            "1920x1080",
            "-framerate",
            "30",
            "-vcodec",
            "mjpeg",
            "-i",
            f"video={self.dispositivo}",
            "-vf",
            "scale=960:-1",
            "-r",
            "15",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-q:v",
            "5",
            "-",
        ]
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
        except Exception as exc:
            self._error = str(exc)
            return

        assert self._proc.stdout is not None
        buf = bytearray()
        while self._corriendo:
            chunk = self._proc.stdout.read(8192)
            if not chunk:
                break
            buf.extend(chunk)
            while True:
                inicio = buf.find(b"\xff\xd8")
                if inicio == -1:
                    if len(buf) > 65536:
                        del buf[:-2]
                    break
                if inicio > 0:
                    del buf[:inicio]
                fin = buf.find(b"\xff\xd9", 2)
                if fin == -1:
                    break
                frame = bytes(buf[: fin + 2])
                del buf[: fin + 2]
                with self._lock:
                    self._jpeg = frame
                    self._lock.notify_all()

        if self._proc is not None and self._proc.stderr is not None:
            err = self._proc.stderr.read().decode("utf-8", "ignore").strip()
            if err:
                self._error = err

    def cerrar(self):
        self._corriendo = False
        with self._lock:
            self._lock.notify_all()
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass


def disparar_parada_emergencia(pi_host: str, pi_puerto: int) -> dict:
    resultado = {"http_stop": False, "ssh_stop": False, "detalle": []}

    def via_http():
        try:
            req = urllib.request.Request(
                f"http://{pi_host}:{pi_puerto}/stop",
                method="POST",
                data=b"",
            )
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                resultado["http_stop"] = resp.status == 200
                resultado["detalle"].append(f"HTTP {resp.status}")
        except Exception as exc:
            resultado["detalle"].append(f"HTTP err: {exc}")

    def via_ssh():
        script = (
            "pkill -INT -f prueba_recoleccion_opencv.py || true; "
            "python3 -c \"import serial,time; s=serial.Serial('/dev/ttyACM0',115200,timeout=0.3); "
            "[s.write(b'0,0.0\\n') for _ in range(5)]; s.close()\" 2>/dev/null || true"
        )
        try:
            proc = subprocess.run(
                [
                    "ssh",
                    "-i",
                    SSH_KEY,
                    "-o",
                    "BatchMode=yes",
                    "-o",
                    "ConnectTimeout=3",
                    f"pi@{pi_host}",
                    script,
                ],
                capture_output=True,
                text=True,
                timeout=6,
            )
            resultado["ssh_stop"] = proc.returncode == 0
            resultado["detalle"].append(f"SSH rc={proc.returncode}")
        except Exception as exc:
            resultado["detalle"].append(f"SSH err: {exc}")

    h1 = threading.Thread(target=via_http)
    h2 = threading.Thread(target=via_ssh)
    h1.start()
    h2.start()
    h1.join(timeout=3.0)
    h2.join(timeout=6.0)
    return resultado


def construir_html(pi_host: str, pi_puerto: int) -> bytes:
    pi_stream = f"http://{pi_host}:{pi_puerto}/stream.mjpg"
    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8" />
<title>Panel en Vivo - Robot UVM</title>
<style>
  body {{ background:#0f1115; color:#f3f4f6; font-family:system-ui,-apple-system,sans-serif; margin:0; padding:16px; }}
  .barra {{ display:flex; align-items:center; justify-content:space-between; gap:16px; flex-wrap:wrap;
            background:#181b22; border:1px solid #2a2f3a; border-radius:12px; padding:14px 18px; margin-bottom:16px; }}
  .btn-stop {{ background:#dc2626; color:#fff; border:none; border-radius:10px; padding:16px 32px;
               font-size:20px; font-weight:800; letter-spacing:0.5px; cursor:pointer; box-shadow:0 4px 16px rgba(220,38,38,0.45); }}
  .btn-stop:hover {{ background:#b91c1c; }}
  .btn-stop:active {{ transform:scale(0.98); }}
  .timer-box {{ display:flex; align-items:center; gap:12px; background:#0f172a; border:1px solid #334155;
                border-radius:10px; padding:10px 18px; }}
  #timer {{ font-family:ui-monospace,Consolas,monospace; font-size:28px; font-weight:800; color:#38bdf8; letter-spacing:1px; }}
  #progreso {{ font-size:15px; font-weight:700; color:#4ade80; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(420px, 1fr)); gap:16px; }}
  .card {{ background:#181b22; border:1px solid #2a2f3a; border-radius:12px; padding:12px; }}
  .card h3 {{ margin:0 0 10px 0; font-size:15px; color:#cbd5e1; }}
  .card img {{ width:100%; height:auto; border-radius:8px; background:#000; display:block; }}
  #estado {{ font-weight:600; color:#94a3b8; }}
</style>
</head>
<body>
  <div class="barra">
    <div>
      <div style="font-size:18px;font-weight:700;">Supervisi&oacute;n en Tiempo Real &mdash; WRO / UVM</div>
      <div id="estado">Listo. Atajo de emergencia: barra ESPACIO o ESC</div>
    </div>
    <div class="timer-box">
      <div id="timer">00:00.0</div>
      <div id="progreso">ESPERA</div>
    </div>
    <button class="btn-stop" onclick="emergencia()">&#128721; PARADA DE EMERGENCIA (STOP)</button>
  </div>
  <div class="grid">
    <div class="card">
      <h3>Webcam USB externa (1080P Web Camera)</h3>
      <img src="/usb.mjpg" alt="Webcam USB" />
    </div>
    <div class="card">
      <h3>C&aacute;mara del Robot Pi 5 ({pi_host}:{pi_puerto})</h3>
      <img src="{pi_stream}" alt="Camara Pi 5" />
    </div>
  </div>
<script>
function fmtTiempo(s) {{
  const m = Math.floor(s / 60);
  const r = (s % 60).toFixed(1).padStart(4, '0');
  return String(m).padStart(2, '0') + ':' + r;
}}
async function actualizarTimer() {{
  try {{
    const r = await fetch('/pi_status', {{ cache: 'no-store' }});
    if (!r.ok) return;
    const d = await r.json();
    const tEl = document.getElementById('timer');
    const pEl = document.getElementById('progreso');
    if (d.online) {{
      tEl.textContent = fmtTiempo(d.transcurrido_s || 0);
      tEl.style.color = (d.tiempo_max_s && d.transcurrido_s >= d.tiempo_max_s - 20) ? '#f87171' : '#38bdf8';
      pEl.textContent = d.iniciada
        ? ((d.entregados || 0) + '/' + (d.total || 0) + ' • ' + (d.estado || ''))
        : 'ESPERANDO GP21';
    }} else {{
      pEl.textContent = 'SIN CORRIDA ACTIVA';
    }}
  }} catch (e) {{}}
}}
setInterval(actualizarTimer, 250);
actualizarTimer();
async function emergencia() {{
  const el = document.getElementById('estado');
  el.textContent = 'ENVIANDO PARADA DE EMERGENCIA...';
  el.style.color = '#fbbf24';
  try {{
    const r = await fetch('/emergency_stop', {{ method: 'POST' }});
    const d = await r.json();
    el.textContent = 'ROBOT DETENIDO (' + (d.detalle || []).join(', ') + ')';
    el.style.color = '#f87171';
  }} catch (e) {{
    el.textContent = 'Error enviando STOP: ' + e;
    el.style.color = '#f87171';
  }}
}}
window.addEventListener('keydown', (e) => {{
  if (e.code === 'Space' || e.key === 'Escape') {{
    e.preventDefault();
    emergencia();
  }}
}});
</script>
</body>
</html>
"""
    return html.encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description="Panel USB + Pi 5 con parada de emergencia")
    parser.add_argument("--puerto", type=int, default=8090)
    parser.add_argument("--dispositivo", default="1080P Web Camera")
    parser.add_argument("--pi-host", default="192.168.0.115")
    parser.add_argument("--pi-puerto", type=int, default=8085)
    args = parser.parse_args()

    webcam = LectorWebcamFFmpeg(args.dispositivo)
    webcam.iniciar()
    html_bytes = construir_html(args.pi_host, args.pi_puerto)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_POST(self):
            if self.path.startswith("/emergency_stop"):
                res = disparar_parada_emergencia(args.pi_host, args.pi_puerto)
                body = json.dumps(res).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_GET(self):
            if self.path.startswith("/pi_status"):
                try:
                    with urllib.request.urlopen(
                        f"http://{args.pi_host}:{args.pi_puerto}/status", timeout=0.6
                    ) as resp:
                        data = json.loads(resp.read().decode("utf-8", "ignore"))
                        data["online"] = True
                except Exception:
                    data = {"online": False}
                body = json.dumps(data).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.startswith("/emergency_stop"):
                res = disparar_parada_emergencia(args.pi_host, args.pi_puerto)
                body = json.dumps(res).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.startswith("/usb.jpg"):
                jpg = webcam.ultimo_jpeg()
                if jpg is None:
                    self.send_response(503)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(jpg)))
                self.end_headers()
                self.wfile.write(jpg)
                return
            if self.path.startswith("/usb.mjpg"):
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "multipart/x-mixed-replace; boundary=usbcamframe",
                )
                self.end_headers()
                while True:
                    jpg = webcam.esperar_jpeg(timeout=0.5)
                    if jpg is None:
                        continue
                    try:
                        self.wfile.write(
                            LIMITE_MJPEG
                            + b"\r\nContent-Type: image/jpeg\r\nContent-Length: "
                            + str(len(jpg)).encode()
                            + b"\r\n\r\n"
                            + jpg
                            + b"\r\n"
                        )
                    except OSError:
                        break
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.end_headers()
            self.wfile.write(html_bytes)

    srv = ThreadingHTTPServer(("127.0.0.1", args.puerto), Handler)
    print(f"[+] Panel USB + Pi 5 activo en http://127.0.0.1:{args.puerto}/")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        webcam.cerrar()


if __name__ == "__main__":
    main()
