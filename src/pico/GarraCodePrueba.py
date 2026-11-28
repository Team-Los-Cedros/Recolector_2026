from machine import Pin, PWM
import time

# Asignación de pines en la Raspberry Pi Pico 2
servo_izq = PWM(Pin(10))  # GPIO 10 -> Lado Izquierdo
servo_der = PWM(Pin(11))  # GPIO 11 -> Lado Derecho

# Configurar frecuencia PWM a 50Hz
servo_izq.freq(50)
servo_der.freq(50)

# LÍMITES FÍSICOS CALIBRADOS
ANGULO_CERRADA = 90
ANGULO_ABIERTA = 135

def mover_garra_a(grados):
    """Calcula y envía el ciclo de trabajo PWM a ambos servos en fase"""
    pulso_min = 1638  
    pulso_max = 8191  
    duty = int(pulso_min + (grados / 180.0) * (pulso_max - pulso_min))
    servo_izq.duty_u16(duty)
    servo_der.duty_u16(duty)

def ciclo_automatico():
    print("=" * 55)
    print("     RUTINA AUTOMÁTICA DE GARRA ACTIVADA")
    print("=" * 55)
    print("Presiona Ctrl+C en Thonny para detener el programa de forma segura.")
    print("-" * 55)

    try:
        while True:
            # 1. PASO A PASO: ABRIR LA GARRA SUAVEMENTE
            print("\n[Abriendo] Llevando garra a 135°...")
            for angulo in range(ANGULO_CERRADA, ANGULO_ABIERTA + 1, 2): # Avanza de 2 en 2 grados
                mover_garra_a(angulo)
                time.sleep(0.04) # Tiempo de espera entre pasos (controla la velocidad)
            
            print("-> Garra completamente ABIERTA. Esperando 2 segundos...")
            time.sleep(2.0) # Tiempo de espera con la garra abierta
            
            # 2. PASO A PASO: CERRAR LA GARRA SUAVEMENTE
            print("\n[Cerrando] Llevando garra a 90°...")
            for angulo in range(ANGULO_ABIERTA, ANGULO_CERRADA - 1, -2): # Retrocede de 2 en 2 grados
                mover_garra_a(angulo)
                time.sleep(0.04)
                
            print("-> Garra completamente CERRADA. Esperando 2 segundos...")
            time.sleep(2.0) # Tiempo de espera con la garra cerrada

    except KeyboardInterrupt:
        print("\n\nAutomatización detenida por el usuario.")

# Ejecutar la rutina automática
ciclo_automatico()

# Limpieza de seguridad al salir
servo_izq.deinit()
servo_der.deinit()
print("Pines liberados. Servos en reposo.")

