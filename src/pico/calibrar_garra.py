"""Prueba visual de una sola pasada para calibrar la garra.

No controla la traccion ni sustituye ``main.py``.  Se ejecuta de forma
independiente en la Pico 2 cuando el robot esta inmovil y supervisado.
Empieza en una posicion intermedia y visita lentamente los dos limites que
venia usando GarraCodePrueba.py.  Al terminar libera los PWM para que el
operador pueda cortar alimentacion sin dejar una orden activa.
"""

from machine import Pin, PWM
import time

PIN_SERVO_IZQ = 10
PIN_SERVO_DER = 11

# Medidos en el montaje actual: 90° deja una separacion de 10 mm y 112° una
# de 80 mm. El objeto mas ancho mide 50 mm, asi que 112° basta para entrar
# alrededor sin usar el extremo mecanico de 135° de la prueba historica.
# No ampliar este rango hasta que se observen los topes mecanicos en persona.
ANGULO_CERRADA = 90
ANGULO_MEDIA = 101
ANGULO_ABIERTA = 112
PASO_GRADOS = 1
PAUSA_PASO_MS = 80
PAUSA_EXTREMO_MS = 3000


def duty_para_grados(grados):
    pulso_min = 1638
    pulso_max = 8191
    return int(pulso_min + (grados / 180.0) * (pulso_max - pulso_min))


def mover(servos, desde, hasta):
    paso = PASO_GRADOS if hasta >= desde else -PASO_GRADOS
    for angulo in range(desde, hasta + paso, paso):
        if (paso > 0 and angulo > hasta) or (paso < 0 and angulo < hasta):
            break
        duty = duty_para_grados(angulo)
        for servo in servos:
            servo.duty_u16(duty)
        time.sleep_ms(PAUSA_PASO_MS)


servo_izq = PWM(Pin(PIN_SERVO_IZQ))
servo_der = PWM(Pin(PIN_SERVO_DER))
servos = (servo_izq, servo_der)
for servo in servos:
    servo.freq(50)

try:
    print("[GARRA] Inicio: inspeccion visual obligatoria.")
    print("[GARRA] Posicion media: %d grados" % ANGULO_MEDIA)
    mover(servos, ANGULO_MEDIA, ANGULO_MEDIA)
    time.sleep_ms(PAUSA_EXTREMO_MS)

    print("[GARRA] Cerrando hacia %d grados" % ANGULO_CERRADA)
    mover(servos, ANGULO_MEDIA, ANGULO_CERRADA)
    time.sleep_ms(PAUSA_EXTREMO_MS)

    print("[GARRA] Abriendo hacia %d grados" % ANGULO_ABIERTA)
    mover(servos, ANGULO_CERRADA, ANGULO_ABIERTA)
    time.sleep_ms(PAUSA_EXTREMO_MS)

    print("[GARRA] Fin. Anota separacion entre dedos y roces observados.")
finally:
    for servo in servos:
        servo.deinit()
