"""Detector Hailo-8 (.hef) para objetos de 4 colores con la interfaz de DetectorOpenCV."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from vision_opencv import COLORES_VALIDOS, DeteccionColor, DetectorOpenCV


CLASES_HAILO = ("amarillo", "verde", "rojo", "azul")
LADO_HAILO = 640
RELLENO_LETTERBOX = (114, 114, 114)


class DetectorHailo:
    """Usa objetos_v0.hef en Hailo-8 para detectar carretes y delega zonas/dibujo a DetectorOpenCV."""

    def __init__(
        self,
        config: dict,
        hef_path: str | Path,
        score_min: float = 0.40,
    ):
        from hailo_platform import (
            ConfigureParams,
            FormatType,
            HEF,
            HailoStreamInterface,
            InferVStreams,
            InputVStreamParams,
            OutputVStreamParams,
            VDevice,
        )

        self.config = config
        self.score_min = float(score_min)
        self._opencv = DetectorOpenCV(config)
        self.ancho = self._opencv.ancho
        self.alto = self._opencv.alto
        self.focal_px = self._opencv.focal_px
        self.cx_centro = self._opencv.cx_centro
        self.y_min = self._opencv.y_min
        self.y_max = self._opencv.y_max
        self.area_zona_min = self._opencv.area_zona_min
        self.area_zona_entrega = self._opencv.area_zona_entrega

        self._hef_path = Path(hef_path)
        if not self._hef_path.is_file():
            raise FileNotFoundError(f"No existe el archivo HEF: {self._hef_path}")

        self._hef = HEF(str(self._hef_path))
        self._vdev = VDevice()
        cfg = ConfigureParams.create_from_hef(
            hef=self._hef, interface=HailoStreamInterface.PCIe
        )
        self._ng = self._vdev.configure(self._hef, cfg)[0]
        self._ng_params = self._ng.create_params()
        in_params = InputVStreamParams.make(self._ng, format_type=FormatType.UINT8)
        out_params = OutputVStreamParams.make(self._ng, format_type=FormatType.FLOAT32)
        self._in_name = self._hef.get_input_vstream_infos()[0].name
        self._out_name = self._hef.get_output_vstream_infos()[0].name

        self._act_ctx = self._ng.activate(self._ng_params)
        self._act_ctx.__enter__()
        self._pipe_ctx = InferVStreams(self._ng, in_params, out_params)
        self._pipe = self._pipe_ctx.__enter__()

    def _letterbox_rgb(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, float, int, int]:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]
        escala = min(LADO_HAILO / w, LADO_HAILO / h)
        nw, nh = round(w * escala), round(h * escala)
        resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
        lienzo = np.full((LADO_HAILO, LADO_HAILO, 3), RELLENO_LETTERBOX, dtype=np.uint8)
        dx, dy = (LADO_HAILO - nw) // 2, (LADO_HAILO - nh) // 2
        lienzo[dy : dy + nh, dx : dx + nw] = resized
        return lienzo, escala, dx, dy

    def detectar(
        self, frame_bgr: np.ndarray, colores: tuple[str, ...] = COLORES_VALIDOS
    ) -> tuple[list[DeteccionColor], list[DeteccionColor]]:
        """Devuelve (objetos_hailo, zonas_opencv) en coordenadas del frame original."""
        lienzo, escala, dx, dy = self._letterbox_rgb(frame_bgr)
        inp = np.expand_dims(np.ascontiguousarray(lienzo), axis=0)
        salida = self._pipe.infer({self._in_name: inp})[self._out_name][0]

        h_orig, w_orig = frame_bgr.shape[:2]
        candidatos: list[tuple[float, str, tuple[int, int, int, int]]] = []
        for cid, dets in enumerate(salida):
            if cid >= len(CLASES_HAILO):
                continue
            color = CLASES_HAILO[cid]
            if color not in colores:
                continue
            for det in dets:
                ymin, xmin, ymax, xmax, score = [float(v) for v in det]
                if score < self.score_min:
                    continue

                x1 = (xmin * LADO_HAILO - dx) / escala
                y1 = (ymin * LADO_HAILO - dy) / escala
                x2 = (xmax * LADO_HAILO - dx) / escala
                y2 = (ymax * LADO_HAILO - dy) / escala

                ix1 = max(0, min(w_orig - 1, int(round(x1))))
                iy1 = max(0, min(h_orig - 1, int(round(y1))))
                ix2 = max(ix1 + 1, min(w_orig, int(round(x2))))
                iy2 = max(iy1 + 1, min(h_orig, int(round(y2))))

                w_box = ix2 - ix1
                h_box = iy2 - iy1
                cx_box = ix1 + w_box // 2
                bottom_y = iy1 + h_box
                area_box = float(w_box * h_box)
                # Descarta detecciones sobre el horizonte del tapete y parches gigantes de zona en piso
                if bottom_y < max(self.y_min, 100) or area_box > 18000.0:
                    continue
                en_boca_centro = bottom_y >= 325 and abs(cx_box - self.cx_centro) <= 75
                if not en_boca_centro:
                    aspect = w_box / float(max(1, h_box))
                    if not (0.38 <= aspect <= 1.55) or area_box > 16000.0:
                        continue
                candidatos.append((score, color, (ix1, iy1, w_box, h_box)))

        candidatos.sort(key=lambda c: c[0], reverse=True)
        finales: list[tuple[float, str, tuple[int, int, int, int]]] = []
        for cand in candidatos:
            ax, ay, aw, ah = cand[2]
            solapado = False
            for _, _, (bx, by, bw, bh) in finales:
                ix1 = max(ax, bx)
                iy1 = max(ay, by)
                ix2 = min(ax + aw, bx + bw)
                iy2 = min(ay + ah, by + bh)
                if ix2 > ix1 and iy2 > iy1:
                    inter = float((ix2 - ix1) * (iy2 - iy1))
                    union = float(aw * ah + bw * bh - inter)
                    if union > 0 and (inter / union) > 0.45:
                        solapado = True
                        break
            if not solapado:
                finales.append(cand)

        objetos: list[DeteccionColor] = []
        for _, color, (ix1, iy1, w_box, h_box) in finales:
            cx = ix1 + w_box // 2
            cy = iy1 + h_box // 2
            bottom_y = iy1 + h_box
            area = float(w_box * h_box)
            rumbo = self._opencv.rumbo_de_cx(cx)

            objetos.append(
                DeteccionColor(
                    color=color,
                    cx=cx,
                    cy=cy,
                    bottom_y=bottom_y,
                    area=area,
                    bbox=(ix1, iy1, w_box, h_box),
                    rumbo_deg=rumbo,
                    es_zona=False,
                )
            )

        objetos.sort(key=lambda d: (d.bottom_y, d.area), reverse=True)
        zonas = self._opencv.detectar_zonas(
            frame_bgr,
            colores=colores,
            objetos_excluir=objetos,
            area_min=self._opencv.area_zona_min_hailo,
        )
        return objetos, zonas

    def borde_negro_cerca(self, frame_bgr: np.ndarray, y_min_borde: int = 275) -> bool:
        return self._opencv.borde_negro_cerca(frame_bgr, y_min_borde=y_min_borde)

    def ultimo_lado_negro(self) -> int:
        return self._opencv.ultimo_lado_negro()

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
        return self._opencv.anotar_frame(
            frame_bgr,
            objetos,
            zonas,
            objetivo=objetivo,
            estado=estado,
            y_abrir_frac=y_abrir_frac,
            pendientes=pendientes,
        )

    def cerrar(self) -> None:
        for attr in ("_pipe_ctx", "_act_ctx", "_vdev"):
            ctx = getattr(self, attr, None)
            if ctx is not None:
                try:
                    ctx.__exit__(None, None, None)
                except Exception:
                    pass
                setattr(self, attr, None)
