"""Validacion de consignas y watchdog para el firmware de la Pico 2.

Este modulo evita dependencias de ``machine`` para que el protocolo se pueda
probar tambien en CPython. En la Pico, ``main.py`` suministra
``time.ticks_diff`` para conservar el manejo correcto del desbordamiento del
contador de milisegundos de MicroPython.
"""


GARRA_MIN_DEG = 90.0
GARRA_MAX_DEG = 112.0


def parsear_consigna(linea):
    """Devuelve ``(velocidad, angulo, kd, garra)`` o ``None`` si es insegura.

    Se aceptan tres formas:
      - ``velocidad,angulo`` -> ``kd=1.0, garra=None``
      - ``velocidad,angulo,kd`` -> ``garra=None``
      - ``velocidad,angulo,kd,garra`` -> ``garra`` en ``[90.0, 112.0]`` o
        ``None`` si viene vacio o ``-1`` (sin cambio).

    Los limites de protocolo son algo mas amplios que los limites mecanicos
    calibrados en direccion; el firmware sigue acotando el servo. En garra se
    impone el rango calibrado [90, 112] para proteger los topes mecanicos.
    """

    try:
        partes = [parte.strip() for parte in str(linea).strip().split(",")]
        if len(partes) not in (2, 3, 4):
            return None
        if any(not parte for parte in partes[:3]):
            return None
        velocidad = int(partes[0])
        angulo = float(partes[1])
        kd = 1.0 if len(partes) == 2 else float(partes[2])
        garra = None
        if len(partes) == 4 and partes[3] != "":
            valor_garra = float(partes[3])
            if valor_garra != -1.0:
                if not GARRA_MIN_DEG <= valor_garra <= GARRA_MAX_DEG:
                    return None
                garra = valor_garra
    except (TypeError, ValueError):
        return None

    # Las comparaciones tambien rechazan NaN e infinitos sin depender de que
    # una version concreta de MicroPython exponga math.isfinite().
    if not -100 <= velocidad <= 100:
        return None
    if not -45.0 <= angulo <= 45.0:
        return None
    if not 0.0 <= kd <= 2.0:
        return None
    return velocidad, angulo, kd, garra


def watchdog_vencido(ahora_ms, ultimo_comando_ms, timeout_ms, ticks_diff):
    """Indica si no ha llegado una consigna valida dentro del plazo."""

    if ultimo_comando_ms is None:
        return True
    return ticks_diff(ahora_ms, ultimo_comando_ms) > int(timeout_ms)


__all__ = ["GARRA_MIN_DEG", "GARRA_MAX_DEG", "parsear_consigna", "watchdog_vencido"]
