"""Deteccion OpenCV (HSV) de objetos y zonas de 4 colores (rojo, verde, azul, amarillo).

Usa Picamera2 con el modo de sensor completo 2304x1296 escalado a 640x360
en RGB888 (sin rotacion 180 grados, consistente con ronda_red/camara_driver.py).
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import time

import cv2
import numpy as np


COLORES_VALIDOS = ("rojo", "verde", "azul", "amarillo")

COLORES_BGR = {
    "rojo": (40, 40, 240),
    "verde": (40, 210, 40),
    "azul": (240, 120, 30),
    "amarillo": (20, 220, 245),
}


@dataclass(frozen=True)
class DeteccionColor:
    color: str
    cx: int
    cy: int
    bottom_y: int
    area: float
    bbox: tuple[int, int, int, int]
    rumbo_deg: float
    es_zona: bool = False


def cargar_config_hsv(ruta: str | Path) -> dict:
    with Path(ruta).open("r", encoding="utf-8") as fh:
        return json.load(fh)


class DetectorOpenCV:
    def __init__(self, config: dict):
        self.config = config
        frame_cfg = config.get("frame", {})
        self.ancho = int(frame_cfg.get("ancho", 640))
        self.alto = int(frame_cfg.get("alto", 360))
        optica_cfg = config.get("optica", {})
        self.focal_px = float(optica_cfg.get("focal_px", 530.5))
        self.cx_centro = float(optica_cfg.get("cx_centro", self.ancho / 2.0))

        roi_cfg = config.get("roi", {})
        self.y_min = int(float(roi_cfg.get("y_min_frac", 0.25)) * self.alto)
        self.y_max = int(float(roi_cfg.get("y_max_frac", 0.98)) * self.alto)

        filt = config.get("filtros_objeto", {})
        self.area_min = float(filt.get("area_min", 350))
        self.area_max = float(filt.get("area_max", 28000))
        self.aspect_min = float(filt.get("aspect_min", 0.40))
        self.aspect_max = float(filt.get("aspect_max", 1.50))
        self.y_boca_garra = int(filt.get("y_boca_garra", 300))
        self.aspect_max_boca = float(filt.get("aspect_max_boca", 2.5))
        self.area_zona_min = float(filt.get("area_zona_min", 32000))
        self.area_zona_min_hailo = float(filt.get("area_zona_min_hailo", 1200))
        self.zona_ancho_min = int(filt.get("zona_ancho_min_px", 75))
        self.zona_aspect_min_lejos = float(filt.get("zona_aspect_min_lejos", 1.8))
        self.area_zona_entrega = float(filt.get("area_zona_entrega", 45000))

        self.rangos_hsv: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
        for color, rangos in config["colores_hsv"].items():
            pares = []
            for bajo, alto in rangos:
                pares.append(
                    (
                        np.array(bajo, dtype=np.uint8),
                        np.array(alto, dtype=np.uint8),
                    )
                )
            self.rangos_hsv[color] = pares

        self._kernel_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        self._kernel_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))

    def rumbo_de_cx(self, cx: float) -> float:
        return math.degrees(math.atan2(cx - self.cx_centro, self.focal_px))

    def _contornos_color(self, roi_hsv: np.ndarray, color: str):
        rangos = self.rangos_hsv.get(color)
        if not rangos:
            return ()

        mascara = None
        for bajo, alto in rangos:
            parcial = cv2.inRange(roi_hsv, bajo, alto)
            mascara = parcial if mascara is None else cv2.bitwise_or(mascara, parcial)

        mascara = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, self._kernel_open)
        mascara = cv2.morphologyEx(mascara, cv2.MORPH_CLOSE, self._kernel_close)
        contornos, _ = cv2.findContours(
            mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        return contornos

    def detectar(
        self, frame_bgr: np.ndarray, colores: tuple[str, ...] = COLORES_VALIDOS
    ) -> tuple[list[DeteccionColor], list[DeteccionColor]]:
        """Devuelve (objetos, zonas_deposito) detectados en el frame BGR."""
        hsv_full = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        roi_hsv = hsv_full[self.y_min : self.y_max, :]

        objetos: list[DeteccionColor] = []
        zonas: list[DeteccionColor] = []

        for color in colores:
            for cnt in self._contornos_color(roi_hsv, color):
                area = float(cv2.contourArea(cnt))
                if area < self.area_min:
                    continue

                x, y, w, h = cv2.boundingRect(cnt)
                y_global = y + self.y_min
                cx = x + w // 2
                cy = y_global + h // 2
                bottom_y = y_global + h
                rumbo = self.rumbo_de_cx(cx)

                if area >= self.area_zona_min:
                    zonas.append(
                        DeteccionColor(
                            color=color,
                            cx=cx,
                            cy=cy,
                            bottom_y=bottom_y,
                            area=area,
                            bbox=(x, y_global, w, h),
                            rumbo_deg=rumbo,
                            es_zona=True,
                        )
                    )
                    continue

                if area > self.area_max or h <= 0:
                    continue

                aspect = w / float(h)
                max_aspect = self.aspect_max_boca if bottom_y >= self.y_boca_garra else self.aspect_max
                if not (self.aspect_min <= aspect <= max_aspect):
                    continue

                objetos.append(
                    DeteccionColor(
                        color=color,
                        cx=cx,
                        cy=cy,
                        bottom_y=bottom_y,
                        area=area,
                        bbox=(x, y_global, w, h),
                        rumbo_deg=rumbo,
                        es_zona=False,
                    )
                )

        # Prioriza objetos mas cercanos (mayor bottom_y, luego mayor area)
        objetos.sort(key=lambda d: (d.bottom_y, d.area), reverse=True)
        zonas.sort(key=lambda d: d.area, reverse=True)
        return objetos, zonas

    def detectar_zonas(
        self,
        frame_bgr: np.ndarray,
        colores: tuple[str, ...] = COLORES_VALIDOS,
        objetos_excluir: list[DeteccionColor] | None = None,
        area_min: float | None = None,
    ) -> list[DeteccionColor]:
        """Detecta zonas triangulares de deposito, excluyendo carretes cercanos."""
        hsv_full = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        y_min_zona = max(self.y_min, int(0.34 * self.alto))
        roi_hsv = hsv_full[y_min_zona : self.y_max, :]
        umbral_area = self.area_zona_min if area_min is None else float(area_min)

        excluir_por_color: dict[str, list[tuple[int, int, int, int]]] = {}
        if objetos_excluir:
            for obj in objetos_excluir:
                excluir_por_color.setdefault(obj.color, []).append(obj.bbox)

        zonas: list[DeteccionColor] = []
        for color in colores:
            bboxes_obj = excluir_por_color.get(color, ())
            for cnt in self._contornos_color(roi_hsv, color):
                area = float(cv2.contourArea(cnt))
                if area < umbral_area:
                    continue

                x, y, w, h = cv2.boundingRect(cnt)
                if w < self.zona_ancho_min or h <= 0:
                    continue
                if (area / float(w * h)) < 0.28:
                    continue
                toca_borde = x <= 8 or (x + w) >= (self.ancho - 8)
                if not toca_borde and area < 8500.0 and (w / float(h)) < self.zona_aspect_min_lejos:
                    continue
                y_global = y + y_min_zona
                bottom_y = y_global + h
                if bottom_y < 142:
                    continue

                es_carrete = False
                for ox, oy, ow, oh in bboxes_obj:
                    ix1 = max(x, ox)
                    iy1 = max(y_global, oy)
                    ix2 = min(x + w, ox + ow)
                    iy2 = min(y_global + h, oy + oh)
                    if ix2 > ix1 and iy2 > iy1:
                        inter = float((ix2 - ix1) * (iy2 - iy1))
                        area_obj = float(max(1, ow * oh))
                        union = float(w * h + area_obj - inter)
                        iou = inter / union if union > 0 else 0.0
                        if area < 1.65 * area_obj or (iou > 0.35 and area < 26000.0):
                            es_carrete = True
                            break
                if es_carrete:
                    continue

                cx = x + w // 2
                cy = y_global + h // 2
                # Descarta el propio carrete sujeto en la boca de la garra si Hailo no lo reporta en un frame
                if (
                    bottom_y >= 325
                    and w < 210
                    and area < 20000.0
                    and abs(cx - self.cx_centro) <= 105
                ):
                    continue

                zonas.append(
                    DeteccionColor(
                        color=color,
                        cx=cx,
                        cy=cy,
                        bottom_y=bottom_y,
                        area=area,
                        bbox=(x, y_global, w, h),
                        rumbo_deg=self.rumbo_de_cx(cx),
                        es_zona=True,
                    )
                )

        zonas.sort(key=lambda d: d.area, reverse=True)
        return zonas

    def borde_negro_cerca(self, frame_bgr: np.ndarray, y_min_borde: int = 275) -> bool:
        """Detecta la linea negra perimetral de descalificacion justo frente a la garra."""
        y_ini = max(0, min(self.alto - 20, int(y_min_borde)))
        y_fin = min(self.alto, 330)
        if y_fin <= y_ini:
            return False
        roi_bgr = frame_bgr[y_ini:y_fin, :]
        roi_hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
        mascara = cv2.inRange(
            roi_hsv,
            np.array([0, 0, 0], dtype=np.uint8),
            np.array([179, 100, 78], dtype=np.uint8),
        )
        # Excluye vinilo azul oscuro / cinta brillante sobre zona azul (B >> R, H~94..136)
        es_azul_hsv = cv2.inRange(
            roi_hsv,
            np.array([94, 50, 25], dtype=np.uint8),
            np.array([136, 255, 255], dtype=np.uint8),
        )
        b_ch = roi_bgr[:, :, 0].astype(np.int16)
        r_ch = roi_bgr[:, :, 2].astype(np.int16)
        es_azul_bgr = ((b_ch - r_ch) >= 25).astype(np.uint8) * 255
        mascara = cv2.bitwise_and(
            mascara, cv2.bitwise_not(cv2.bitwise_or(es_azul_hsv, es_azul_bgr))
        )

        # Excluye la zona central de la boca/garra para no confundir sombras del carrete
        y_boca_rel = max(0, 275 - y_ini)
        cx_i = int(round(self.cx_centro))
        x1_b = max(0, cx_i - 65)
        x2_b = min(self.ancho, cx_i + 65)
        mascara[y_boca_rel:, x1_b:x2_b] = 0

        kernel_fino = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        mascara = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, kernel_fino)
        mascara = cv2.morphologyEx(mascara, cv2.MORPH_CLOSE, self._kernel_close)
        contornos, _ = cv2.findContours(
            mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        for cnt in contornos:
            area = float(cv2.contourArea(cnt))
            if area < 400.0:
                continue
            x_c, _, w, _ = cv2.boundingRect(cnt)
            if w >= 95:
                cx_b = x_c + w / 2.0
                self._ultimo_lado_negro = -1 if cx_b < self.cx_centro else 1
                return True
        self._ultimo_lado_negro = 0
        return False

    def ultimo_lado_negro(self) -> int:
        return getattr(self, "_ultimo_lado_negro", 0)

    def anotar_frame(
        self,
        frame_bgr: np.ndarray,
        objetos: list[DeteccionColor],
        zonas: list[DeteccionColor],
        objetivo: DeteccionColor | None = None,
        estado: str = "",
        y_abrir_frac: float = 0.68,
        pendientes: list[str] | None = None,
    ) -> np.ndarray:
        vis = frame_bgr.copy()
        cx_line = int(round(self.cx_centro))
        y_abrir = int(round(y_abrir_frac * self.alto))

        cv2.line(vis, (0, self.y_min), (self.ancho, self.y_min), (120, 120, 120), 1)
        cv2.line(vis, (0, y_abrir), (self.ancho, y_abrir), (0, 200, 255), 1)
        cv2.putText(
            vis,
            f"ABRIR y={y_abrir}",
            (self.ancho - 115, max(18, y_abrir - 5)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (0, 200, 255),
            1,
        )
        cv2.line(vis, (cx_line, self.y_min), (cx_line, self.alto), (180, 180, 180), 1)
        cv2.putText(
            vis,
            f"cx={cx_line}",
            (min(self.ancho - 65, cx_line + 4), self.y_min + 14),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.38,
            (180, 180, 180),
            1,
        )

        for y_tick in range(180, 341, 20):
            if self.y_min <= y_tick < self.alto:
                cv2.line(vis, (0, y_tick), (8, y_tick), (160, 160, 160), 1)
                cv2.putText(
                    vis,
                    str(y_tick),
                    (11, y_tick + 4),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.35,
                    (170, 170, 170),
                    1,
                )

        ctrl = self.config.get("control", {})
        y_ini = int(ctrl.get("y_zona_aprox_inicio", 195))
        err_lejos = int(ctrl.get("err_x_zona_lejos_px", 65))
        err_cerca = int(ctrl.get("err_x_zona_cerca_px", 34))
        boca_y_min = int(ctrl.get("boca_y_min", 340))
        boca_tol = int(ctrl.get("boca_cx_tol_px", 60))
        pts_embudo = np.array(
            [
                [max(0, cx_line - err_lejos), y_ini],
                [min(self.ancho - 1, cx_line + err_lejos), y_ini],
                [min(self.ancho - 1, cx_line + err_cerca), y_abrir],
                [max(0, cx_line - err_cerca), y_abrir],
            ],
            dtype=np.int32,
        )
        cv2.polylines(vis, [pts_embudo], isClosed=True, color=(0, 220, 120), thickness=1)
        cv2.putText(
            vis,
            f"ZONA APROX y={y_ini}",
            (max(4, cx_line - err_lejos + 4), max(18, y_ini - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (0, 220, 120),
            1,
        )

        cv2.rectangle(
            vis,
            (max(0, cx_line - boca_tol), boca_y_min),
            (min(self.ancho - 1, cx_line + boca_tol), self.alto - 1),
            (255, 180, 0),
            1,
        )
        cv2.putText(
            vis,
            f"GARRA y>={boca_y_min} +/-{boca_tol}",
            (max(4, cx_line - boca_tol + 4), max(18, boca_y_min - 5)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (255, 180, 0),
            1,
        )

        for z in zonas:
            x, y, w, h = z.bbox
            bgr = COLORES_BGR.get(z.color, (255, 255, 255))
            cv2.rectangle(vis, (x, y), (x + w, y + h), bgr, 1)
            cv2.putText(
                vis,
                f"ZONA:{z.color}",
                (x + 4, max(18, y + 16)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                bgr,
                1,
            )

        for det in objetos:
            x, y, w, h = det.bbox
            bgr = COLORES_BGR.get(det.color, (255, 255, 255))
            es_obj = objetivo is not None and det == objetivo
            grosor = 3 if es_obj else 2
            cv2.rectangle(vis, (x, y), (x + w, y + h), bgr, grosor)
            cv2.circle(vis, (det.cx, det.bottom_y), 4, bgr, -1)
            etiqueta = f"{det.color} cx={det.cx} by={det.bottom_y} A={int(det.area)}"
            if es_obj:
                etiqueta = "* " + etiqueta
            cv2.putText(
                vis,
                etiqueta,
                (x, max(16, y - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                bgr,
                2 if es_obj else 1,
            )

        resumen = f"Estado: {estado}" if estado else "Solo vision OpenCV"
        if pendientes is not None:
            resumen += f" | Pendientes: {','.join(pendientes) if pendientes else 'ninguno'}"
        cv2.rectangle(vis, (0, 0), (self.ancho, 26), (20, 20, 20), -1)
        cv2.putText(
            vis,
            resumen,
            (8, 18),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (240, 240, 240),
            1,
        )
        return vis


def tolerancia_zona_aprox(
    bottom_y: int,
    y_inicio: int,
    y_abrir: int,
    err_lejos: float,
    err_cerca: float,
) -> float:
    """Semiancho permitido del embudo de aproximacion segun cercania vertical."""
    if y_abrir <= y_inicio:
        return float(err_cerca)
    t = max(0.0, min(1.0, (bottom_y - y_inicio) / float(y_abrir - y_inicio)))
    return float(err_lejos) + t * (float(err_cerca) - float(err_lejos))


def esta_en_garra(
    objetos: list[DeteccionColor],
    color: str,
    cx_centro: float,
    boca_y_min: int = 330,
    boca_cx_tol: int = 75,
) -> bool:
    """Indica si el carrete del color dado aparece dentro de la boca de la garra."""
    for det in objetos:
        if det.color == color and det.bottom_y >= boca_y_min and abs(det.cx - cx_centro) <= boca_cx_tol:
            return True
    return False


def abrir_camara(
    ancho: int = 640,
    alto: int = 360,
    sensor: tuple[int, int] = (2304, 1296),
    bloquear_ae: bool = True,
):
    """Inicializa Picamera2 con el modo de sensor completo sin rotacion."""
    from picamera2 import Picamera2

    cam = Picamera2()
    config = cam.create_video_configuration(
        main={"size": (ancho, alto), "format": "RGB888"},
        raw={"size": sensor},
    )
    cam.configure(config)
    cam.start()
    time.sleep(2.0 if bloquear_ae else 0.8)

    if bloquear_ae:
        meta = cam.capture_metadata()
        controles = {"AeEnable": False, "AwbEnable": False}
        if meta.get("ExposureTime"):
            controles["ExposureTime"] = meta["ExposureTime"]
        if meta.get("AnalogueGain"):
            controles["AnalogueGain"] = meta["AnalogueGain"]
        if meta.get("ColourGains"):
            controles["ColourGains"] = tuple(meta["ColourGains"])
        cam.set_controls(controles)
        time.sleep(0.3)

    return cam
