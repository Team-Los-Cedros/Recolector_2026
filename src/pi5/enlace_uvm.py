"""Enlace serial con la Pico 2 extendido para la prueba de recoleccion UVM.

Mantiene compatibilidad total con las tramas historicas de ``ronda_red`` y
agrega lectura del campo ``GARRA:<grados>`` y envio opcional del cuarto campo
de consigna ``velocidad,angulo,kd,garra``.
"""
from __future__ import annotations

import threading
import time

import serial

PUERTO_PICO = "/dev/ttyACM0"
BAUDRATE_PICO = 115200
TIMEOUT_TELEMETRIA = 0.5
US_MIN_VALIDO = 20.0
US_MAX_VALIDO = 4000.0
US_SENSOR_A_CULATA = 34.0
GARRA_MIN_DEG = 90.0
GARRA_MAX_DEG = 112.0
COLORES_PISO = (
    "NARANJA",
    "AZUL",
    "ROJO",
    "VERDE",
    "AMARILLO",
    "NEGRO",
    "PISTA",
    "NINGUNO",
    "ERROR",
    "SIN_SENSOR",
)


class EnlaceUVM:
    def __init__(self, puerto: str = PUERTO_PICO, baudrate: int = BAUDRATE_PICO):
        self._ser = serial.Serial(puerto, baudrate=baudrate, timeout=0.05)
        self._lock = threading.Lock()

        self._yaw_crudo = 0.0
        self._cero_yaw = None
        self._t_ultima_imu = 0.0

        self._us_mm = None
        self._t_ultimo_us = 0.0
        self._color_piso = None
        self._garra_deg = None
        self._t_ultima_garra = 0.0
        self._watchdog_ok = False

        self._corriendo = True
        self._hilo = threading.Thread(target=self._hilo_lectura, daemon=True)
        self._hilo.start()

    def _hilo_lectura(self):
        while self._corriendo:
            try:
                if self._ser.in_waiting > 0:
                    linea = self._ser.readline().decode("utf-8", errors="ignore").strip()
                    if linea.startswith("IMU:"):
                        self._parsear(linea)
            except (ValueError, IndexError):
                pass
            except serial.SerialException:
                time.sleep(0.2)
            time.sleep(0.005)

    def _parsear(self, linea: str):
        ahora = time.time()
        campos = {}
        for trozo in linea.split(","):
            if ":" in trozo:
                clave, _, valor = trozo.partition(":")
                campos[clave.strip()] = valor.strip()

        with self._lock:
            if "IMU" in campos:
                try:
                    self._yaw_crudo = float(campos["IMU"])
                    self._t_ultima_imu = ahora
                    if self._cero_yaw is None:
                        self._cero_yaw = self._yaw_crudo
                except ValueError:
                    pass
            if "US" in campos:
                try:
                    us = float(campos["US"])
                    if US_MIN_VALIDO <= us <= US_MAX_VALIDO:
                        self._us_mm = us
                        self._t_ultimo_us = ahora
                    else:
                        self._us_mm = None
                except ValueError:
                    self._us_mm = None
            if "COLOR" in campos:
                c = campos["COLOR"]
                if c in COLORES_PISO:
                    self._color_piso = (
                        None
                        if c in ("SIN_SENSOR", "PISTA", "NINGUNO", "ERROR")
                        else c
                    )
            if "GARRA" in campos:
                try:
                    g = float(campos["GARRA"])
                    if 0.0 <= g <= 180.0:
                        self._garra_deg = g
                        self._t_ultima_garra = ahora
                except ValueError:
                    pass
            if "WD" in campos and campos["WD"] in ("OK", "STOP"):
                self._watchdog_ok = campos["WD"] == "OK"

    def garra_deg(self):
        with self._lock:
            if self._garra_deg is None:
                return None
            if (time.time() - self._t_ultima_garra) > TIMEOUT_TELEMETRIA:
                return None
            return self._garra_deg

    def ultrasonido_mm(self):
        with self._lock:
            if self._us_mm is None:
                return None
            if (time.time() - self._t_ultimo_us) > TIMEOUT_TELEMETRIA:
                return None
            return max(0.0, self._us_mm - US_SENSOR_A_CULATA)

    def color_piso(self):
        with self._lock:
            return self._color_piso

    def watchdog_ok(self):
        with self._lock:
            return self._watchdog_ok

    def fijar_cero(self):
        with self._lock:
            self._cero_yaw = self._yaw_crudo

    def heading(self):
        with self._lock:
            if self._cero_yaw is None:
                return 0.0
            return self._yaw_crudo - self._cero_yaw

    def heading_valido(self):
        with self._lock:
            return (time.time() - self._t_ultima_imu) < TIMEOUT_TELEMETRIA

    def led(self, modo: str):
        try:
            self._ser.write(f"LED:{modo}\n".encode())
        except serial.SerialException:
            pass

    def enviar(self, velocidad: int, angulo: float, kd: float = 1.0, garra: float | None = None):
        if garra is not None:
            garra_acotada = max(GARRA_MIN_DEG, min(GARRA_MAX_DEG, float(garra)))
            linea = f"{int(velocidad)},{angulo:.2f},{kd:.2f},{garra_acotada:.1f}"
        elif kd != 1.0:
            linea = f"{int(velocidad)},{angulo:.2f},{kd:.2f}"
        else:
            linea = f"{int(velocidad)},{angulo:.2f}"
        try:
            self._ser.write((linea + "\n").encode())
        except serial.SerialException:
            pass

    def detener(self):
        for _ in range(5):
            self.enviar(0, 0.0)
            time.sleep(0.01)

    def cerrar(self):
        self._corriendo = False
        try:
            self.detener()
            self._ser.close()
        except Exception:
            pass
