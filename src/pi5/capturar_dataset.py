#!/usr/bin/env python3
"""Captura pasiva de imagenes para el dataset de recoleccion UVM.

Solo usa la Pi Camera: no abre el puerto de la Pico ni controla actuadores.
Cada foto se acompana de una fila en ``capturas.csv``. Las etiquetas YOLO se
crean despues, tras seleccionar las fotos utiles.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime
from pathlib import Path
import time

from picamera2 import Picamera2


SENSOR_COMPLETO = (2304, 1296)


def argumentos() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Captura pasiva para dataset UVM")
    parser.add_argument(
        "--salida",
        type=Path,
        default=Path.home() / "dataset_uvm" / datetime.now().strftime("%Y%m%d_%H%M%S"),
        help="Carpeta nueva donde se guardaran las fotos",
    )
    parser.add_argument("--cantidad", type=int, default=200)
    parser.add_argument("--intervalo", type=float, default=0.7, help="Segundos entre fotos")
    parser.add_argument("--ancho", type=int, default=1280)
    parser.add_argument("--alto", type=int, default=720)
    parser.add_argument("--calentamiento", type=float, default=2.0)
    return parser.parse_args()


def main() -> int:
    args = argumentos()
    if args.cantidad < 1 or args.intervalo <= 0 or args.ancho < 2 or args.alto < 2:
        raise SystemExit("cantidad, intervalo y resolucion deben ser positivos")

    salida = args.salida.expanduser().resolve()
    if salida.exists():
        raise SystemExit("La carpeta de salida ya existe: %s" % salida)
    salida.mkdir(parents=True)
    manifest = salida / "capturas.csv"

    camara = Picamera2()
    config = camara.create_still_configuration(
        main={"size": (args.ancho, args.alto), "format": "RGB888"},
        raw={"size": SENSOR_COMPLETO},
    )
    camara.configure(config)
    try:
        camara.start()
        time.sleep(args.calentamiento)
        print("[DATASET] Carpeta: %s" % salida)
        print("[DATASET] %d fotos cada %.2f s. Ctrl-C cancela con seguridad." % (
            args.cantidad, args.intervalo
        ))
        with manifest.open("w", newline="", encoding="utf-8") as archivo:
            escritor = csv.writer(archivo)
            escritor.writerow(("archivo", "fecha_iso", "indice"))
            for indice in range(1, args.cantidad + 1):
                nombre = "uvm_%05d.jpg" % indice
                destino = salida / nombre
                camara.capture_file(str(destino))
                ahora = datetime.now().isoformat(timespec="seconds")
                escritor.writerow((nombre, ahora, indice))
                archivo.flush()
                print("[DATASET] %d/%d %s" % (indice, args.cantidad, nombre))
                if indice < args.cantidad:
                    time.sleep(args.intervalo)
    except KeyboardInterrupt:
        print("\n[DATASET] Captura detenida por operador.")
    finally:
        camara.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
