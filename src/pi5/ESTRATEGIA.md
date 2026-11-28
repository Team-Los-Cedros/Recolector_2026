# Estrategia propuesta — Robot recolector UVM 2026

> **Estado: propuesta sin aprobar. No se ha escrito codigo.** Este documento es
> el entregable previo a programar. Todo numero marcado como *calculado* sale de
> aritmetica sobre valores ya medidos del repositorio o sobre la geometria
> observada en las fotos; todo numero marcado como *medido* viene de una sesion
> de banco documentada. Nada aqui es un resultado de vision, agarre o
> navegacion de esta competencia: no hay todavia una corrida real.

---

## 0. Lo que las fotos cambian respecto del encargo escrito

Cinco hechos nuevos, cada uno con consecuencia de diseno:

1. **La pista es un cuadrado con el rombo inscrito en los puntos medios.** Los
   cuatro vertices del rombo blanco tocan el centro de cada lado; los cuatro
   triangulos de color son los cuadrantes de esquina (verde arriba-izq, rojo
   arriba-der, amarillo abajo-izq, azul abajo-der en la foto cenital). Con
   3 x 3 m eso da, *calculado*: lado del rombo 2121 mm, triangulos rectangulos
   isosceles de catetos 1500 mm e hipotenusa 2121 mm, y **radio inscrito de
   440 mm** en cada triangulo. Esos 440 mm son la subzona segura de deposito:
   margen de sobra para un robot de 210 mm. **Es una buena noticia** — la
   condicion 2 de entrega (seccion 6.1) no va a ser la que falle.
2. **Los objetos estan separados y en retícula**, ~16-17 piezas repartidas por
   el rombo con unos 25-30 cm entre vecinos. No hay apilamiento ni contacto.
   El riesgo de derribar vecinos baja mucho respecto de lo que temia, y la
   regla de via libre (seccion 3.4) pasa de critica a barata.
3. **La garra es una pinza horizontal, no una pinza que levanta.** En las fotos
   los dos Geekservo tienen el eje vertical y los dedos (vigas Technic
   amarillas) barren en el plano horizontal. **El objeto no se levanta: se
   sujeta por la cintura y se arrastra.** Esto cambia el transporte, el
   soltado y la verificacion (secciones 5 y 6).
4. **Los dos servos estan montados en espejo.** Se ve en las dos fotos (abierta
   y cerrada): los brazos salen en sentidos opuestos. **R7 queda cerrado**: el
   mismo duty a los dos servos es correcto y la tabla de apertura significa lo
   que dice.
5. **La lona es brillante y hay un marco de patrocinadores con logos de
   colores.** Los reflejos especulares son visibles en las tres fotos, y el
   marco exterior esta lleno de logotipos rojos, verdes, azules y amarillos
   justo al otro lado del borde negro. **Los dos son peligros de vision
   nuevos** (R10, R12).

Y sobre el modelo: **confirmado que el de `red_pilares` no se usa.** El dataset
nuevo ya esta en Roboflow con tres entrenamientos. Eso tiene una consecuencia
seria que trato en la seccion 4.2: **dos de esas tres arquitecturas no se
pueden compilar a HEF con la cadena que este repositorio tiene probada.**

### 0.1 El reglamento oficial, transcrito de la fuente

Texto recuperado de la pagina oficial de modalidades del Campeonato de
Robotica UVM (sede Estovacuy, Carvajal, Trujillo; contacto Ing. Roberto Di
Michele). **El sitio vivo esta tras Cloudflare y devuelve 403**; esto viene de
la instantanea archivada del 15-04-2026.

> Recoleccion de objetos — Crea un vehiculo que sea capaz de reconocer y
> clasificar objetos segun su color.
>
> - Vehiculo autonomo, con bateria. No se permite controlarlo a control remoto.
> - **Tamano maximo del robot: 30 cm por lado extendido**
> - Objetos de dimensiones de entre: 3 y 5 cm de diametro por 3 y 5 cm de altura
> - **Objetos de peso: de 20 a 40 g**
> - **Forma del objeto, casi cilindrico, tipo reloj de arena, para facilitar el agarre**
> - Pista de: 3 x 3 m
> - Area de recoleccion por colores
> - Variedad de colores: 4 colores diferentes.
> - **Ganador: Menor tiempo y efectividad de recoleccion y organizacion**
> - Tiempo maximo 5 minutos
> - **Penalizacion por color equivocado**

**Lo que esto confirma.** La pista de 3 x 3 m, los cuatro colores, los cinco
minutos y la penalizacion por color equivocado: la estrategia de este documento
se escribio sobre esas premisas y siguen en pie. Dos detalles son ademas buenas
noticias: la forma de reloj de arena **esta puesta a proposito para facilitar
el agarre**, asi que la pinza horizontal de la seccion 5 trabaja con el diseno
y no contra el; y los **20-40 g** confirman que arrastrar el objeto cuesta poca
friccion.

**Lo que esto cambia.**

1. **El tiempo es criterio de victoria, no solo un tope.** "Menor tiempo y
   efectividad" significa que terminar antes puntua. Eso refuerza la regla de
   agrupar por color (3.4) y anade una conducta: **si se entregan todos los
   objetos, la ronda se cierra de inmediato**, no se gasta el resto de los
   cinco minutos. `FINALIZAR` deja de ser solo el caso de tiempo agotado.
2. **"30 cm por lado extendido" se mide con la garra ABIERTA.** El chasis mide
   130 x 210 mm, pero la garra abierta anade voladizo y ancho. Es una cota
   nueva que el robot WRO nunca tuvo que cumplir en esta forma. **Hay que
   medirlo con regla** (R11).
3. **Los 20-40 g tambien son un riesgo.** Un objeto tan ligero se vuelca o se
   desplaza con un roce minimo. Sube el peso de "objetos derribados" como
   metrica y refuerza la regla de via libre.

**Lo que el reglamento NO dice, y sigue abierto:** cuantos objetos hay, cuantos
puntos vale cada uno, **cuanto resta exactamente la penalizacion**, los
criterios de desempate, si se permite empujar en vez de agarrar, y si el robot
puede salir del rombo. Esas cinco siguen siendo preguntas para la organizacion
(seccion 10).

**Dos advertencias sobre esta fuente.** La pagina dice "Para este ano 2025" en
la modalidad de batalla, asi que **puede ser el reglamento de la edicion 2025 y
no el de 2026**: hay que confirmarlo con la organizacion antes de dar por buena
ni una linea. Y el **boton de parada de emergencia que algunos resumenes
atribuyen a todas las modalidades aparece solo en "Soluciones industriales"**,
no en recoleccion de objetos; conviene llevarlo igual, pero no es exigencia de
esta categoria segun este texto.

---

## 1. Hardware y software reutilizable del repositorio

### 1.1 Lo que el robot ya es, medido

| Magnitud | Valor | Origen |
| :--- | :--- | :--- |
| Dimensiones | 130 mm ancho x 210 mm largo | medido 06-09, `configuracion.json` |
| Batalla | 140 mm | medido 06-09 |
| Voladizo delantero | 55 mm | medido 06-09 |
| Masa | 720 g (sin la garra) | BOM.md |
| Radio de giro (linea media, adelante) | 228 mm a la izq. / **260 mm a la der.** | `chassis.turn_radius_left_mm` y `_right_mm` |
| Radio de giro exterior / interior | 350-370 / 180-195 mm | medido con marcadores, README 7.6 |
| Radio de giro en reversa | ~306 mm **inferido, sin medir** | README linea 1630 |
| Banda barrida en giro a tope | 170-175 mm | medido |
| Camara: altura del lente | 145 mm | medido 04-09, **anterior a montar la garra** |
| Camara: posicion longitudinal | 126 mm **detras** del eje del LiDAR | medido 04-09 |
| Camara: cabeceo | 9,6 deg hacia el suelo | regla, **poco fiable** |
| HFOV efectivo | 68,2 deg a 1536x864 | medido con `calib_fov.py` |
| Limites del servo de direccion | 70 der. / 90 centro / 115 izq. | calibrado, `pico/main.py` |
| Consumo en marcha | 1,39 A | medido con multimetro 06-09 |
| Hailo-8 en banco | 310 FPS, 12,8 ms de pipeline | medido 14-09 |

### 1.2 Software reutilizable **tal cual**

| Modulo | Que aporta | Veredicto |
| :--- | :--- | :--- |
| `legacy/ronda_nueva/geometria_suelo.py` | Homografia imagen->suelo: `desde_montaje()`, `desde_correspondencias()` (DLT normalizado de Hartley), `ProyectorSuelo` con prueba de horizonte (`w>0`), `error_de_reproyeccion()` en mm | **Copiar. Es la pieza mas valiosa del repo para este reto.** Tiene test propio y resuelve exactamente "pixel -> milimetros del marco del robot" |
| `ronda_red/camara_driver.py` | Picamera2 a 1280x720 desde el modo de sensor 2304x1296 (sensor completo, pixeles cuadrados, sin recorte lateral), captura por callback en hilo | **Copiar.** La leccion documentada —pedir 4:3 de un sensor 16:9 tira un tercio del campo— aplica igual |
| `ronda_red/optica.py` | Modelo pixel->rumbo con focal y centro optico **medidos**, y el *candado de coherencia* que mata el import si el tamano de captura no coincide con el calibrado | **Copiar el patron**, recalibrar los numeros |
| `ronda_red/enlace_pico.py` | Serie con la Pico: hilo lector, parseo **por nombre de campo**, candado de valores conocidos, caducidad (`None` = sin evidencia, no un numero viejo) | **Copiar y extender** |
| `pico/protocolo_seguro.py` | Validacion de consigna y watchdog sin depender de `machine` (probable en CPython) | **Copiar y extender** con el campo de garra |
| `legacy/ronda_nueva/vision_pista.py` | **El poligono de espacio libre**: mascara de suelo -> componente conectado que contiene la semilla del borde inferior -> contorno **rellenado**; los objetos apoyados quedan dentro como agujeros. Y **el punto de contacto** en vez del centroide | **Copiar la idea completa.** El rombo blanco es el suelo sembrado y los objetos son sus agujeros: encaje directo |
| `ronda_red/vision_red.py` | Envoltura de inferencia Hailo: hilo aparte, **un solo hueco de cuadro**, letterbox 640 con relleno 114, deshacer escala y relleno, CSV por inferencia | **Copiar la arquitectura.** "La red nunca bloquea el control" ya esta probado en esta Pi 5 |
| `red_pilares/convertir_hailo8.py` + `modelo.alls` + `nms_config.json` | Cadena ONNX -> HAR -> cuantizacion con **imagenes reales** -> HEF para `hailo8` | **Copiar la cadena**, `classes: 2` -> `4`. Ver la advertencia de arquitectura en 4.2 |
| `ronda_curvas/esperar_boton.py` | Puerta de arranque: LED parpadeando = listo, boton GP21, codigo de salida 0/1 | **Copiar** |
| `ronda_curvas/registro_metricas.py` | CSV por ciclo con cada campo documentado | **Copiar el patron**, campos nuevos |
| `legacy/ronda_nueva/hardware.py` | Imports de Raspberry diferidos al instanciar: el modulo se importa en Windows | **Copiar el patron.** Es lo que permite probar sin robot |

### 1.3 Lo que **no** se reutiliza, y por que

- **`red_pilares/pilares_v0.hef` y `.pt`: no sirven**, confirmado por ti. Dos
  clases, otro objeto, otra escala, y su precision **nunca se valido en pista**
  (casilla pendiente en su propio README). No hay nada demostrado que heredar.
- **Las maquinas de estado de navegacion** (`ronda_curvas/navegacion.py`,
  175 KB; `ronda_red/navegacion.py`, 167 KB; `parqueo.py`): resuelven seguir un
  pasillo entre muros con LiDAR. No se tocan.
- **`comun/lidar_*.py`, `ultrasonido.py`, `lidar_mascara.py`**: prohibidos aqui.
  **Nota:** el modulo `ultrasonido` se importa hoy en `try/except` y degrada a
  `US:-1`; en el firmware nuevo **se retira**, no se deja degradando.
- **`vision.py` de cualquier ronda**: umbrales HSV atados a los pilares.

### 1.4 Dos huecos de firmware que hoy hacen el reto imposible

**(a) El TCS3472 cuelga de la Pico, no de la Pi 5.** Bus I2C1 (`GP18` SDA /
`GP19` SCL), y su clasificador vive en `pico/main.py`, que solo sabe devolver
`NARANJA`, `AZUL`, `PISTA`, `NINGUNO`, `ERROR` — las clases de la ronda WRO. Hay
que **reescribir el clasificador** (cuatro colores + blanco + negro) y ampliar
la trama. Y `enlace_pico.py` tiene un candado de valores conocidos
(`COLORES_PISO`) que hay que actualizar **en el mismo cambio**, o los colores
nuevos se descartan en silencio.

**(b) La garra no existe en el firmware de carrera.** `GP10`/`GP11` solo se
manejan desde scripts que se ejecutan *en lugar* de `main.py`. Hoy **es
imposible mover la garra y conducir a la vez**. Verificado que los pines estan
libres: `main.py` usa GP12, GP14-15, GP16-19, GP22, GP26-28.

---

## 2. Arquitectura propuesta para `recoleccion_uvm`

```text
src/pi5/recoleccion_uvm/
  ESTRATEGIA.md            este documento
  config.json              toda constante medible, con su procedencia anotada
  camara_driver.py         Picamera2, sensor completo, callback  (de ronda_red)
  geometria_suelo.py       homografia + ProyectorSuelo           (de ronda_nueva)
  optica.py                focal/centro medidos + candado de coherencia
  enlace_pico.py           serie: consigna de 4 campos, telemetria por nombre
  vision_pista.py          OpenCV: rombo, triangulos, borde negro, espacio libre
  vision_objetos.py        Hailo: 4 clases -> detecciones en mm del marco robot
  localizador.py           pose del robot en el marco de la PISTA
  planificador.py          eleccion de objetivo (funcion de coste, 3.4)
  piloto.py                arcos cortos Ackermann + correccion visual frecuente
  garra.py                 secuencia de agarre, sin estado implicito
  maquina_estados.py       la FSM de la seccion 3.1
  telemetria.py            CSV por ciclo + eventos de decision + vídeo
  ronda.py                 entrada; --simulacion, --pasivo, --sin-motor
  esperar_boton.py         puerta de arranque                   (de ronda_curvas)
  herramientas/
    calibrar_suelo_uvm.py  homografia con cuadricula impresa (sin LiDAR)
    calibrar_tcs.py        firma de los 4 colores + blanco + negro, luz real
    capturar_dataset.py    captura etiquetable (ampliar el de Roboflow)
    ver_vision.py          panel web de diagnostico
    diag_garra.py          garra sola, robot elevado
  tests/                   pruebas en CPython, sin robot, sin picamera2
  red_objetos/
    dataset.yaml  convertir_hailo8.py  modelo.alls  nms_config.json
```

### 2.1 Cinco reglas de arquitectura, cada una contra un fallo concreto

1. **Dos procesos, no uno.** La Pico corre el lazo fisico con su watchdog de
   500 ms; la Pi 5 decide. Ya es asi y funciona.
2. **La red neuronal nunca bloquea el control.** Hilo aparte, un hueco de
   cuadro, se descarta la muestra vieja. Patron de `vision_red.py`.
3. **Todo dato de percepcion lleva edad y caduca a `None`.** Un dato rancio es
   peor que ninguno: `None` obliga al llamador a decidir, un numero viejo no.
4. **Candados de coherencia que mueren en el import.** Tamano de captura contra
   calibracion, y **orden de clases del HEF contra `config.json`**.
5. **Ningun modulo de percepcion manda sobre un actuador.** La FSM es el unico
   sitio donde una deteccion se vuelve movimiento, y el unico con pruebas.

### 2.2 Protocolo serie propuesto

```text
Pi 5 -> Pico :  "<velocidad>,<angulo>,<kd>,<garra>\n"
                 garra en grados absolutos, acotada a [90, 112] en el FIRMWARE
                 se conservan las formas de 2 y 3 campos (compatibilidad)

Pico -> Pi 5 :  "IMU:<g>,COLOR:<nombre>,GARRA:<grados>,WD:<OK|STOP>\n"
                 COLOR en {AMARILLO, VERDE, ROJO, AZUL, BLANCO, NEGRO,
                           NINGUNO, ERROR}
                 se retira el campo US (ultrasonido prohibido)
```

**El acotado vive en el firmware.** Una trama corrupta no puede abrir la garra
mas alla del limite fisico medido. Y el watchdog de 500 ms **no debe tocar la
garra**: si la Pi se cae con un objeto sujeto, lo correcto es frenar y
*mantener* la garra donde esta. Abrirla suelta el objeto en sitio incorrecto.

---

## 3. Estrategia visual y de navegacion

### 3.1 Maquina de estados

Acepto la del encargo con cuatro cambios, cada uno con su razon:

```text
ESPERA  ──boton──> CALIBRAR_VISION ──> LOCALIZAR_PISTA ──> BUSCAR_OBJETO
                                                                │
                    ┌───────────────────────────────────────────┘
                    v
              ELEGIR_OBJETIVO ──> APROXIMAR ──> ALINEAR_GARRA ──> AGARRAR
                    ^                 │             │               │
                    │          (sin via libre)  (reencuadre)        v
                    └──── REENCARAR <─┘             │        VERIFICAR_AGARRE
                                                    └───────────┐   │
                                                                │   │ ok
                                       LOCALIZAR_DESTINO <──────────┘
                                                │
                                           TRANSPORTAR ──> CONFIRMAR_ZONA
                                                                │
                                                      ┌─────────┴── discrepancia
                                                      v                  │
                                                   SOLTAR            REUBICAR
                                                      │                  │
                                             VERIFICAR_ENTREGA <─────────┘
                                                      │
                                           BUSCAR_OBJETO / FINALIZAR

  RECUPERAR : desde cualquier estado  (atasco, borde, dato incierto)
  ABORTAR   : desde cualquier estado  (fallo de camara, 5 min, SIGINT)
```

**Cambio 1 — `REENCARAR` es un estado, no un detalle de `APROXIMAR`.** Con
radio de giro de 228-260 mm segun el lado (se disena con 260, el peor caso) y
batalla de 140 mm, el robot **no puede corregir error
lateral en corto**: a 200 mm de un objeto, 30 mm de desalineamiento son
geometricamente incorregibles hacia adelante. La unica maniobra valida es
retroceder y volver a encarar. Va a pasar muchas veces por ronda, asi que
merece estado propio y contador propio. **Es el riesgo numero uno** (R1).

**Cambio 2 — `REUBICAR` en vez de reintentar `TRANSPORTAR`.** Si la camara dice
"estoy en el verde" y el TCS3472 dice otra cosa, lo que puede fallar es la
pose, no el color. Reintentar con la misma pose mala da el mismo resultado.

**Cambio 3 — `ABORTAR` separado de `RECUPERAR`.** `RECUPERAR` intenta seguir;
`ABORTAR` para en seguro. Camara caida, comunicacion perdida o tiempo agotado
no son recuperables, y mezclarlos con un atasco lleva a reintentar a ciegas.

**Cambio 4 — `CALIBRAR_VISION` fija la exposicion y la cierra.** Con lona
brillante esto no es cosmetico: un auto-exposure abierto persiguiendo un
reflejo mueve todos los umbrales de color a mitad de ronda.

### 3.2 Por que localizar en el marco de la pista

El reto no es "ve un objeto y agarralo", es "recoge ~16 objetos y lleva cada
uno a una de cuatro esquinas, en 5 minutos, sin pisar el borde". Eso pide pose:

- El triangulo de destino puede estar **fuera del campo de vision** cuando se
  agarra el objeto (HFOV 68 deg contra una pista de 3 x 3 m). Sin pose no se
  sabe hacia donde girar.
- La funcion de coste (3.4) necesita distancias a las cuatro esquinas.
- El borde negro es la frontera que descalifica; saber donde esta sin verlo es
  lo que permite ir rapido por el centro.

**La pista es el mejor marcador fiducial posible**, y ahora que veo la
geometria lo es aun mas: los **cuatro vertices del rombo caen en los puntos
medios de los lados**, y los cuatro triangulos tienen vertices en las esquinas.
Son ocho puntos notables de coordenadas conocidas. Con dos o mas visibles y la
homografia del suelo, la pose sale por minimos cuadrados — el mismo problema
que `calibrar_desde_muros.py` resuelve con paredes.

Tres capas:

| Capa | Fuente | Cadencia | Para que |
| :--- | :--- | :--- | :--- |
| Pose absoluta | Vertices del rombo / triangulos + borde negro, proyectados | cuando haya >=2 referencias | corregir la deriva |
| Pose relativa | Modelo Ackermann (angulo de servo + velocidad comandada) | cada ciclo | puentear entre correcciones |
| Rumbo | MPU6050 (`IMU:`) | 20 Hz | sostener el rumbo en los arcos |

**La odometria por PWM sobreestima ~25 %** (medido en el banco de dos pilares),
asi que la capa relativa vale para **decimas de segundo, no segundos**. De ahi
la regla: arcos cortos con correccion visual frecuente, nunca una trayectoria
larga a ciegas.

### 3.3 La zona ciega — el numero mas importante del documento

*Calculado* con los valores del montaje anterior a la garra (altura 145 mm,
cabeceo 9,6 deg, HFOV 68,17 deg a 1536x864, lente 126 mm detras del eje del
LiDAR que esta a 137 mm del eje trasero, batalla 140, voladizo 55):

```text
VFOV                       41,7 deg
rayo del borde inferior    9,6 + 20,85 = 30,45 deg bajo la horizontal
suelo visible desde        145 / tan(30,45) = 247 mm delante del LENTE
el lente esta              184 mm detras del parachoques
  => suelo visible desde   ~63 mm delante del parachoques
```

Concuerda con `min_forward_mm: 60.0` del JSON, que se fijo empiricamente.
**Un objeto entre las mordazas es invisible para la camara.** Y el
`configuracion.json` ya enmascara el 28-65 % horizontal del 18 % inferior del
cuadro porque ahi sale el propio robot: **con la garra montada esa mascara
crece**, y en las fotos los dedos amarillos quedan por delante y por debajo del
chasis, justo en esa franja.

Tres decisiones de diseno salen de aqui:

1. **Los ultimos ~60-90 mm de aproximacion son ciegos.** Se recorren por pose
   relativa, a velocidad minima, desde una pose anotada *antes* de perder de
   vista el objeto.
2. **La verificacion de agarre no puede mirar la garra** (seccion 5.3).
3. **Hay que medir si subir el cabeceo compensa.** Mas cabeceo acerca el borde
   inferior pero recorta el alcance, y el alcance es lo que localiza la pista.
   `calibrar_suelo.py --cobertura` da la respuesta **hoy, sin robot y sin
   pista**.

> **Ojo con los valores de montaje del JSON.** En el historial del proyecto, las
> tres cotas de montaje que se dieron por buenas ahi resultaron desviadas al
> remedirlas. Y las fotos muestran la camara sobre un mastil amarillo por
> encima de la Pi 5, en un montaje que **no es el que se midio el 04-09**. Los
> 145 mm y los 9,6 deg se vuelven a medir antes de calibrar.

### 3.4 Eleccion del siguiente objetivo

```text
coste = w1 * dist_aproximacion    (mm por el arco Ackermann real, no la recta)
      + w2 * giro_requerido       (deg de reencare antes de poder encarar)
      + w3 * dist_entrega         (del objeto a su triangulo)
      + w4 * riesgo_colision      (vecinos dentro de la banda barrida de 175 mm)
      + w5 * (1 - confianza_color)
      + w6 * proximidad_al_borde
      - w7 * bonus_mismo_destino  (el anterior fue del mismo color)
```

Cuatro reglas que mandan sobre el coste:

1. **Confianza de color bajo el umbral => no se recoge.** Regla del encargo, sin
   excepciones. El objeto descartado **se reevalua** desde otro angulo; no se
   tacha para siempre.
2. **Via libre obligatoria.** Con la retícula observada (25-30 cm entre piezas)
   esto casi siempre se cumple, pero la comprobacion se queda.
3. **Agrupar por color.** El transporte es el gasto dominante: cuatro amarillos
   seguidos cuestan mucho menos que amarillo-verde-amarillo-verde. Con ~16
   objetos y 5 minutos, esto decide cuantos caben.
4. **Presupuesto de tiempo.** Con menos de `t_ciclo_medido * 1,3` restante no se
   empieza un ciclo nuevo; si hay objeto sujeto, se entrega.
5. **Cerrar la ronda en cuanto no quede nada util.** El reglamento premia el
   menor tiempo (0.1), asi que sin objetos detectables y sin objeto sujeto se
   va a `FINALIZAR` de inmediato. Para no cerrar por un fallo de vision, hace
   falta **un barrido completo sin detecciones** antes de darlo por terminado.

### 3.5 Velocidades

| Situacion | Velocidad |
| :--- | :--- |
| Busqueda / transporte por el centro | nominal |
| A menos de 400 mm de un objeto o del borde negro | reducida |
| Aproximacion final y zona ciega | minima |
| Dentro de un triangulo de deposito | minima |
| Dato de percepcion caducado (`None`) | parada |

Las cifras se fijan en banco (seccion 8), no aqui.

---

## 4. Deteccion: Hailo + OpenCV

Adopto el reparto del encargo: **Hailo detecta y clasifica objetos; OpenCV se
encarga de la geometria fija de la pista.** Son problemas de naturaleza
distinta — los objetos varian en pose, escala y oclusion (lo que una red hace
bien); la pista es geometria conocida con regiones grandes de color (lo que
OpenCV hace mas rapido y de forma auditable).

### 4.1 OpenCV: pista

Reutilizando el poligono de espacio libre de `vision_pista.py`:

1. Mascara de suelo (baja saturacion, alto valor) -> componente conectado que
   contiene la semilla del borde inferior -> **contorno rellenado**. Eso da el
   poligono del rombo blanco con los objetos dentro, como agujeros.
2. El **borde negro** es la mascara de valor bajo, proyectada a mm: es la
   frontera que descalifica. **Importante con estas fotos:** el borde negro es
   tambien la linea que separa el campo del marco de patrocinadores, asi que
   sirve de doble muro — geometrico y de vision (ver R12).
3. Los **cuatro triangulos** son las regiones grandes y saturadas. De cada uno:
   color, area, vertices, y **el punto interior mas alejado de todo borde**
   (transformada de distancia sobre su mascara). Ese es el blanco de deposito,
   y *calculado* sobre la geometria observada tiene **440 mm de holgura** hasta
   cualquier borde.
4. Rombo + triangulos -> pose (3.2).

Todo en pixeles primero, en mm despues, por la homografia. **Nunca se decide en
pixeles**: ese fue el error documentado que costo la geometria de la evasion.

### 4.2 Hailo: el problema de la arquitectura — leelo antes de entrenar mas

Los tres entrenamientos de Roboflow que me muestras:

| Modelo | Arquitectura | mAP (valid) | Licencia |
| :--- | :--- | :---: | :--- |
| Uvm 11 | **Roboflow 3.0 Object Detection (Accurate)** | 94,8 % | AGPL-3.0 |
| Uvm 9 | **RF-DETR (Nano)** | 83,7 % | Apache-2.0 |
| Uvm 7 | **RF-DETR (Nano)** | 86,0 % | Apache-2.0 |

**El de 94,8 % es el que no puedes llevar al Hailo.** Roboflow 3.0 es una
arquitectura propietaria de la plataforma: se despliega a traves de su propio
servidor de inferencia, no entrega pesos exportables a ONNX, y por tanto no
entra en la cadena `ONNX -> HAR -> HEF`. Sin exportacion no hay HEF, y sin HEF
el AI HAT+ de 26 TOPS no lo ejecuta. Ese 94,8 % mide lo bueno que es tu
dataset, no lo que el robot va a correr.

**RF-DETR si tiene pesos abiertos y exporta a ONNX, pero la cadena de este
repositorio no lo compila tal cual.** El `modelo.alls` que ya funciona usa
`nms_postprocess(..., meta_arch=yolov8, engine=cpu)` con tres decodificadores
de caja en strides 8/16/32 y `regression_length=16`. RF-DETR es familia DETR:
prediccion directa de conjunto, **sin NMS y sin esos decodificadores**. Esa
receta no le aplica, y no hay en este repositorio ni una sola evidencia de que
se haya compilado un DETR para este chip.

**Recomendacion, y es la unica con evidencia detras:**

```text
exportar el DATASET de Roboflow en formato YOLOv8
  -> entrenar YOLOv8n (o YOLO11n) en local, transfer learning desde COCO
  -> validar sobre un split que NO se uso para entrenar
  -> export ONNX
  -> convertir_hailo8.py  (classes: 4, hw_arch='hailo8',
                           calibracion con 256 imagenes REALES de train)
  -> objetos_v0.hef
  -> vision_objetos.py en la Pi 5
```

Lo que se conserva de Roboflow es **lo valioso**: el dataset etiquetado y la
particion. Lo que se cambia es la arquitectura, para que el resultado pueda
correr donde tiene que correr. El mAP bajara respecto del 94,8 %, y eso esta
bien: 86 % que corre a 300 FPS en el robot vale mas que 95 % que no arranca.

Dos notas mas:
- **AGPL-3.0 en el modelo de 94,8 %**: si el repositorio del equipo es publico
  y el modelo acabara dentro, conviene mirar que implica antes, no despues.
- **El dataset esta fechado el 15-11-2025.** Confirma que corresponde a estos
  mismos objetos, esta misma lona y esta misma camara. Un dataset tomado con
  otra camara o sobre otra lona explica un mAP alto que luego no aparece.

Clases congeladas en `config.json` con candado contra el HEF:

```text
0: objeto_amarillo   1: objeto_verde   2: objeto_rojo   3: objeto_azul
```

> **El orden de las clases es la trampa numero tres del README de
> `red_pilares`**, donde invertir rojo y verde hacia que el robot pasara cada
> pilar por el lado contrario. Aqui invertir dos clases es una penalizacion por
> entrega equivocada en cada objeto de esos dos colores. De ahi el candado.

Las otras dos trampas documentadas aplican igual, y las tres **fallan en
silencio**: no dividir entre 255 (la normalizacion viaja dentro del grafo), y
deshacer escala y relleno del letterbox al recuperar coordenadas.

### 4.3 Tres cosas especificas de estos objetos

**(a) Son pequenos.** Con 30-50 mm y esta optica, a 2 m un objeto mide *unos
23 px de alto* (*calculado*: f = 1135 px a 1536 de ancho). Tras el letterbox a
640, menos. Hay que **declarar un alcance fiable con un numero medido** en vez
de suponer que se ven de punta a punta de la pista. Si el alcance util resulta
ser ~1,2 m, la busqueda se hace por barrido en arcos y no desde una esquina.

**(b) La forma de carrete ayuda y estorba.** Silueta distintiva, buena para una
red. Pero **el punto de contacto con el suelo es un disco estrecho**, asi que
el borde inferior de la caja da una base pequena y el error de proyeccion al
suelo sera mayor que con un pilar de base ancha. Se mide (metrica de error de
posicion), no se supone.

**(c) En la foto cenital hay dos piezas que parecen casi negras** (una arriba
al centro, otra al borde derecho del rombo). Pueden ser azules en sombra, o
puede haber un quinto tipo de pieza. **Pregunta 3 de la seccion 10.** Si
existe una pieza negra o neutra, es una clase mas y probablemente un objeto que
**no se debe recoger**, lo que cambia el dataset y la FSM.

### 4.4 El color se decide dos veces, por caminos independientes

La clase de la red es una evidencia; el color HSV del parche dentro de la caja
es otra. **Confianza alta solo si concuerdan.** Son caminos genuinamente
independientes (pesos aprendidos contra umbrales en HSV), asi que su acuerdo
significa algo. Si discrepan, baja la confianza y la regla de 3.4 no recoge.

---

## 5. Agarre y verificacion

### 5.1 Lo que las fotos cambian: es una pinza, no una mano que levanta

Los dos Geekservo tienen el eje **vertical** y los dedos barren en el plano
**horizontal**. El objeto no sube: se sujeta por la cintura del carrete y se
**arrastra** por la lona. Tres consecuencias:

1. **El transporte es arrastre.** Hay friccion contra la lona, y el objeto
   puede volcar si se tira de el con brusquedad o se gira cerrado. Transporte
   en arcos suaves, a velocidad reducida, y **sin giros a tope con el objeto
   sujeto** hasta medir si vuelca.
2. **La cintura es el punto de agarre, y tiene una altura.** Los dedos tienen
   que entrar a la altura del estrechamiento, no por encima del disco superior
   ni por debajo del inferior. **Es una cota que hay que medir**: altura de la
   cintura del objeto contra altura de los dedos amarillos (pregunta 7).
3. **Soltar es abrir y retroceder.** Si solo se abre, el objeto queda entre los
   dedos y se lo lleva el robot al moverse. `SOLTAR` es: abrir a 112, confirmar
   la apertura por telemetria, y **retroceder** antes de declarar la entrega.

### 5.2 La secuencia

```text
1. ALINEAR_GARRA : objeto centrado en el eje del robot, dentro de +-15 mm de
                   banda lateral, a 200-250 mm.
                   Si no se puede alinear hacia adelante -> REENCARAR.
2. abrir a 112 deg, CON EL ROBOT PARADO.
3. anotar pose relativa y distancia al objeto (ultimo dato visual bueno).
4. APROXIMAR a velocidad minima, cerrando el lazo con la camara mientras el
   objeto se vea (hasta ~63 mm del parachoques).
5. recorrer la zona ciega por pose relativa, a velocidad minima.
6. DETENER. Confirmar la parada por telemetria, no por haber mandado 0.
7. cerrar a 90 deg.
8. retroceder lentamente ~150 mm, arrastrando.
9. VERIFICAR_AGARRE (5.4).
```

**La garra no se mueve con el robot en marcha.** Regla del encargo, impuesta
donde de verdad se garantiza: **el firmware ignora un cambio de consigna de
garra si `velocidad != 0`**. Un bug en la Pi no puede violarla.

**El rango 90-112 deg no se amplia** sin evidencia fisica y tu aprobacion.

### 5.3 La cuenta de la apertura

De tu tabla: 90 -> 10 mm, 101 -> 40 mm, 112 -> 80 mm. Lineal a tramos,
~2,7 mm/deg en el primero y ~3,6 mm/deg en el segundo.

- **112 deg (80 mm)**: con el objeto mas ancho (50 mm) deja 15 mm por lado.
  Correcto para entrar alrededor.
- **90 deg (10 mm)**: cierra 20-40 mm **por debajo** del diametro. El cierre es
  **por presion**, contra la elasticidad de las vigas Technic y de los servos,
  no un cierre geometrico. Dos cosas que medir antes de confiar: el consumo y
  el calentamiento con los servos en bloqueo sostenido (R5), y si la presion
  empuja el carrete hacia arriba o hacia afuera por la cintura en vez de
  sujetarlo.
- **101 deg (40 mm)** puede ser el cierre util para los objetos de 30-35 mm.
  Se decide con los objetos en la mano.

### 5.4 Verificacion de agarre: por ausencia en el suelo

La camara no ve la garra (3.3). Propuesta:

```text
tras cerrar, retroceder ~150 mm (la pose previa esta anotada)
  -> mirar el parche de suelo donde estaba el objeto
  -> no hay objeto de ese color ahi ni cerca  => AGARRADO
  -> sigue ahi                                => FALLO, reintentar (tope 2)
  -> hay uno desplazado cerca                 => FALLO + objeto derribado
```

Funciona porque el agarre **arrastra**: si el objeto viene con el robot,
permanece en la zona ciega y el parche queda limpio; si el agarre fallo, el
objeto se queda donde estaba y se ve. El tercer caso —derribado y desplazado—
es la razon de mirar *cerca* del punto y no solo el punto. El retroceso de
150 mm hace falta de todas formas para poder girar con el radio de 260 mm.

**Alternativas si falla**, por coste: (a) subir el cabeceo para que la camara
vea los dedos, al precio del alcance (3.3); (b) un microswitch en el fondo de
la garra. **Ninguna se propone hoy**: primero se mide si la de ausencia sirve.

---

## 6. Entrega y confirmacion con el TCS3472

### 6.1 Las tres condiciones

La garra se abre **solo** si se cumplen las tres a la vez:

| # | Condicion | Quien la verifica | Que error ataja |
| :---: | :--- | :--- | :--- |
| 1 | El triangulo visible es el del color del objeto que llevo | OpenCV + pose | entregar en la esquina equivocada |
| 2 | Estoy dentro de la subzona segura (hasta 440 mm de holgura, *calculado*) | homografia + transformada de distancia | pisar el borde negro o soltar a caballo de dos zonas |
| 3 | N lecturas consecutivas del color esperado bajo el frontal | TCS3472 via Pico | que la pose este mal y la camara se equivoque de triangulo |

**Si 1 y 3 discrepan, la garra no se abre.** La FSM va a `REUBICAR`, se mueve y
vuelve a `CONFIRMAR_ZONA`, con tope de intentos. Agotados los intentos el
objeto **se conserva**: una penalizacion por color incorrecto cuesta mas que no
entregar.

### 6.2 Por que el TCS3472 es confirmacion y no localizacion

Ve un parche de pocos cm2 bajo el frontal. Sin saber donde esta el robot, "veo
verde" no dice en que parte del verde se esta. Es un **sensor de llegada**.
Adopto la restriccion del encargo tal cual.

### 6.3 Lo que hay que construir para que sirva

1. **Reescribir el clasificador del firmware.** El actual tiene umbrales de
   tono cableados para naranja (5-42 deg) y azul (180-245 deg). Para cuatro
   colores hay que medir la firma de cada lona bajo la luz real y elegir
   umbrales que no se solapen. `herramientas/calibrar_tcs.py` hace eso.
2. **Mantener la calibracion de blanco al arranque.** `calibrar_suelo_inicial()`
   promedia la saturacion del piso blanco y fija el umbral que separa blanco de
   color. **Encaja mejor aqui que en la ronda WRO**: el robot arranca sobre el
   rombo blanco por definicion.
3. **Ampliar `COLORES_PISO` en `enlace_pico.py`**, o los colores nuevos se
   descartan en silencio por el candado anti-trama-truncada.
4. **N lecturas consecutivas, no promedio movil.** El firmware promedia con
   ventana de 4; para una decision irreversible interesa **unanimidad** de N
   consecutivas. Punto de partida: 5.
5. **Medir la distancia del sensor al punto de soltado.** El TCS3472 va delante
   del eje delantero; el objeto queda donde esten los dedos. **No es el mismo
   punto.** Hay que comprobar que ambos caen dentro de la subzona segura.
6. **La lona es brillante.** Un reflejo especular bajo el sensor sube el valor y
   baja la saturacion: parece blanco. El candado "N consecutivas" ayuda, pero
   hay que mirar si hace falta una pantalla contra luz ambiente.

---

## 7. Riesgos tecnicos, por prioridad

### R1 — Cinematica Ackermann contra el agarre de precision. **Critico.**
Radio de giro 228 mm a la izquierda y 260 a la derecha, batalla 140 mm, sin
pivote. **La asimetria importa**: un reencare hacia la derecha cuesta mas
espacio que hacia la izquierda, asi que el planificador debe preferir el lado
barato cuando pueda elegir. Meter una pinza de 80 mm
alrededor de un objeto de 30-50 mm pide pocos milimetros de error lateral, y
**en los ultimos 200 mm ese error ya no se corrige hacia adelante**. Decide si
el robot puede competir.
*Mitigacion:* `REENCARAR` como estado de primera clase; aproximacion desde lejos
y alineada en vez de por la curva mas corta; **medir el radio de giro en
reversa**, que sigue sin medirse (~306 mm inferidos) y es la entrada que
gobierna el reencare. Si el reencare sale demasiado caro en tiempo, la
conversacion que toca es mecanica (dedos mas largos o acampanados), no de
software.

### R2 — Zona ciega de ~63 mm delante del parachoques. **Critico.**
El agarre termina a ciegas, la verificacion no puede mirar la garra, y la
odometria **sobreestima un 25 %**.
*Mitigacion:* `calibrar_suelo.py --cobertura` hoy; calibrar la escala de la
odometria antes de confiar en el tramo ciego; verificacion por ausencia (5.4).

### R3 — La arquitectura del modelo entrenado no llega al Hailo. **Critico, y nuevo.**
El de 94,8 % (Roboflow 3.0) no exporta a ONNX; los RF-DETR no encajan con la
receta `meta_arch=yolov8` que es lo unico probado en este repositorio. **Hoy no
hay camino demostrado de esos tres modelos al AI HAT+.**
*Mitigacion:* reentrenar YOLOv8n/YOLO11n sobre el mismo dataset de Roboflow y
usar la cadena del repo (4.2). Decision a tomar antes de seguir entrenando.

### R4 — Objetos pequenos para una entrada de 640. **Alto.**
~23 px de alto a 2 m, *calculado*. Mas el riesgo de desequilibrio de clases que
ya se documento con `pilares_v0` (25 % mas rojos que verdes), que con cuatro
clases y penalizacion por color incorrecto sale mas caro aqui.
*Mitigacion:* dataset balanceado a proposito; medir deteccion por rango de
distancia y declarar un alcance fiable honesto; evaluar entrada de 960; doble
via de color (4.4).

### R5 — Presupuesto electrico de tres servos. **Medio, facil de cerrar.**
El XL1509 da 6,0 V / 2 A y hoy alimenta un servo. La garra anade dos, y el
cierre por presion los deja **en bloqueo sostenido**, su condicion de maximo
consumo — no un pico transitorio.
*Mitigacion:* medirlo con el ANENG M118A, robot elevado. Si no da, linea
aparte. Lo que **no** se debe hacer es colgarlos de la linea de la Pi 5: la
separacion en tres etapas es lo que evita que un pico reinicie la Raspberry.

### R6 — El objeto arrastrado puede volcar o escaparse. **Medio, y nuevo.**
La pinza no levanta (5.1). Un giro cerrado con el carrete sujeto puede tumbarlo
o soltarlo, y un objeto volcado probablemente ya no sea agarrable.
*Mitigacion:* transporte en arcos suaves; medir en banco el radio minimo de giro
con objeto sujeto; metrica de "objetos perdidos en transporte".

### R7 — El TCS3472 confirma un punto distinto del que recibe el objeto. **Medio.**
Seccion 6.3.5. Se cierra con una regla y una resta.

### R8 — Firmware nuevo en el camino critico. **Medio.**
Tocar `main.py` (garra + cuatro colores + retirar ultrasonido) afecta al lazo
que sostiene servo, motor y watchdog. Un error ahi para el robot entero.
*Mitigacion:* `protocolo_seguro.py` se prueba en CPython sin Pico; el firmware
nuevo se valida con el **robot elevado e inmovilizado** antes de tocar suelo.

### R9 — Cinco minutos para ~16 objetos. **Medio.**
A 35 s por ciclo caben 8 — la mitad. El tiempo por ciclo es la metrica que
gobierna la estrategia, y hasta medirlo la funcion de coste esta sin calibrar.

### R10 — Lona brillante. **Medio, y mas serio de lo que parecia.**
Los reflejos especulares se ven en las tres fotos. Afectan a los umbrales HSV,
a la mascara de suelo (un reflejo es alto valor y baja saturacion: parece
blanco) y al TCS3472.
*Mitigacion:* exposicion fija al arrancar; dataset en tres condiciones de luz,
como se hizo con los pilares; la mascara de suelo por componente conectado
tolera reflejos mejor que un umbral por pixel.

### R11 — La cota de 30 cm con la garra abierta. **Alto, y nuevo: es de admision.**
El reglamento limita a **30 cm por lado en la posicion mas extendida** (0.1).
El chasis mide 130 x 210 mm, pero la garra abierta anade voladizo al frente y
ancho a los lados, y en las fotos los dedos amarillos se abren bastante. Si se
pasa, el robot **no compite**: no es un riesgo de rendimiento, es de admision.
*Mitigacion:* medirlo con regla hoy mismo, en la pose de maxima extension (garra
a 112 deg y volante a tope, que es cuando el ancho crece a 140 mm). Si queda
justo, la apertura operativa puede bajarse de 112 a lo que de el margen, al
precio de holgura de agarre — pero eso es una decision tuya, no mia.

### R12 — El marco de patrocinadores. **Medio, y nuevo.**
Al otro lado del borde negro hay logotipos rojos, verdes, azules y amarillos.
Un detector de regiones de color los puede tomar por triangulos, y la red los
puede tomar por objetos.
*Mitigacion:* **el borde negro recorta la region de interes**. Nada mas alla del
borde negro entra en la percepcion, ni para OpenCV ni para la red. Es una regla
de una linea y conviene ponerla desde el primer dia.

---

## 8. Plan incremental de pruebas

**Regla que gobierna todas las fases: nada se mueve sin que confirmes que
pulsaste el boton de inicio.** Y cada aviso dice si la prueba mueve **garra**,
**direccion** o **traccion**.

### Fase 0 — Sin robot, sin pista *(se puede hacer hoy)*
| # | Prueba | Mueve | Criterio |
| :---: | :--- | :--- | :--- |
| 0.1 | `calibrar_suelo.py --cobertura`: barrido de altura y cabeceo | nada | tabla cabeceo -> (suelo visible desde, alcance util) para decidir R2 |
| 0.2a | Andamiaje de `red_objetos/`: cadena de 4 clases adaptada de la de pilares | nada | **HECHO.** Scripts compilan, `nms_config` sale con 4 clases y su estructura coincide con la del HEF que si funciono |
| 0.2b | **Entrenar YOLOv8n** sobre el dataset de Roboflow | nada | matriz de confusion 4x4 por clase, no solo el mAP. **Necesita GPU: no la hay en la maquina del equipo** |
| 0.2c | **Compilar el HEF** con `convertir_hailo8.py` | nada | existe un `objetos_v0.hef` valido para `hailo8`; cierra R3. **Necesita Linux con el DFC: no lo hay aqui** |
| 0.3 | Pruebas unitarias de `protocolo_seguro` extendido (4 campos) en CPython | nada | consigna corrupta, garra fuera de rango y garra con velocidad != 0: las tres rechazadas |
| 0.4 | Pruebas unitarias de la FSM con percepcion simulada | nada | cada transicion de 3.1 ejercitada; ninguna abre la garra sin las 3 condiciones de 6.1 |
| 0.5 | Funcion de coste contra escenarios sinteticos | nada | el objetivo elegido es el esperado en 6 escenarios a mano |
| 0.6 | Homografia contra correspondencias sinteticas | nada | `error_de_reproyeccion` < 10 mm |

### Fase 1 — Robot elevado e inmovilizado, con acceso local a la Pi
*(bloqueada por la VPN: la camara no se ha podido verificar todavia)*
| # | Prueba | Mueve | Criterio |
| :---: | :--- | :--- | :--- |
| 1.1 | Camara viva a 1280x720 desde el modo 2304x1296 | nada | recorte `(0,0,4608,2592)` en la metadata, pixeles cuadrados |
| 1.2 | **Remedir** altura, cabeceo y posicion del lente en el montaje CON garra | nada | contrastado con el JSON; **se espera desviacion** |
| 1.3 | Consumo de los tres servos con la garra en bloqueo | **garra** | corriente sostenida contra los 2 A del XL1509 (R5) |
| 1.4 | `diag_garra.py`: 90 / 101 / 112 deg, diez ciclos | **garra** | apertura repetible, sin roces, sin calentamiento |
| 1.5 | Firmware nuevo: telemetria de 4 campos y watchdog | **garra, direccion** | el watchdog frena y centra, y **deja la garra donde esta** |
| 1.6 | Agarre a mano del carrete, a varias alturas de cintura | **garra** | 10 de 10 sujeciones; se observa si desliza o se escapa (5.3, R6) |
| 1.7 | `objetos_v0.hef` vivo en la Pi 5 | nada | la via de inferencia carga y da detecciones; latencia medida |

### Fase 2 — Suelo plano y cuadricula impresa, sin pista
| # | Prueba | Mueve | Criterio |
| :---: | :--- | :--- | :--- |
| 2.1 | Homografia por correspondencias contra la cuadricula | nada | error de reproyeccion < 15 mm sobre puntos **no usados** en el ajuste |
| 2.2 | Verificar la zona ciega medida contra los 63 mm calculados | nada | discrepancia explicada antes de seguir |
| 2.3 | Escala de la odometria: arcos conocidos, pose real con cinta | **traccion, direccion** | factor medido (se parte del +25 % conocido) |
| 2.4 | **Radio de giro en reversa** | **traccion, direccion** | cierra el ultimo hueco geometrico del repo (R1) |
| 2.5 | Giro con objeto sujeto, sobre superficie similar | **todo** | radio minimo sin volcar el carrete (R6) |

### Fase 3 — Con pista y objetos
| # | Prueba | Mueve | Criterio |
| :---: | :--- | :--- | :--- |
| 3.1 | Ampliar el dataset si hace falta: 3 condiciones de luz, 4 colores balanceados | nada | instancias equilibradas; confirmado que cubre esta lona y esta camara |
| 3.2 | Firmas del TCS3472: 4 colores + blanco + negro, con y sin reflejo | nada | clases separables, sin solape |
| 3.3 | Rombo, triangulos y borde negro por OpenCV, robot quieto en varias poses | nada | vertices y blancos de deposito en mm, contra cinta |
| 3.4 | Pose en el marco de la pista, 10 poses colocadas a mano | nada | error de posicion y de rumbo contra cinta |
| 3.5 | Validacion del HEF: **matriz de confusion 4x4** | nada | es la que predice las entregas erroneas, no el mAP |
| 3.6 | Deteccion en vivo por rango de distancia | nada | alcance fiable declarado con un numero (R4) |
| 3.7 | Ciclo de agarre completo, un objeto, sin entrega | **todo** | tasa de agarre y reencares por agarre |
| 3.8 | Ciclo de entrega completo, un objeto | **todo** | la garra no se abre si falta cualquiera de las 3 condiciones |
| 3.9 | Ronda completa cronometrada | **todo** | metricas de la seccion 9; **se graba en vídeo** |

**Cada corrida de la fase 3 se graba con la cenital 1080p y se analiza junto al
CSV.** Cuando el registro y el vídeo se contradicen, manda el vídeo.

### Modos de `ronda.py`
- `--simulacion`: ni motores ni garra; percepcion de archivo o sintetica.
- `--pasivo`: camara y Hailo vivos, decisiones calculadas y registradas, **cero
  consignas de movimiento**. El modo para mirar que decidiria el robot.
- `--sin-motor`: garra habilitada, traccion inhibida. Para el banco elevado.
- Paradas seguras: SIGINT (**nunca SIGTERM** — el precedente del repo es que un
  SIGTERM deja el motor girando con la ultima consigna), fallo de camara,
  telemetria caducada, watchdog en STOP.

---

## 9. Metricas registradas

Un CSV por ciclo, un CSV de eventos de decision, y el vídeo cenital.

### 9.1 Las nueve exigidas
| Metrica | Como se calcula |
| :--- | :--- |
| Tasa de deteccion de objetos | detectados / presentes (del vídeo cenital) |
| Precision de color | clase correcta / detectados, **y matriz de confusion 4x4** |
| Error de posicion en el suelo | posicion proyectada vs. cinta |
| Tasa de agarre | agarres confirmados / intentos |
| Tasa de entrega correcta | entregas en el color correcto / soltados |
| Objetos derribados | del vídeo, mas la deteccion de desplazamiento de 5.4 |
| Tiempo por ciclo | de `ELEGIR_OBJETIVO` a `VERIFICAR_ENTREGA` |
| Numero de recuperaciones | entradas en `RECUPERAR` |
| Tiempo total de ronda | boton a `FINALIZAR` |

### 9.2 Las que anado, y por que cada una
| Metrica | Por que |
| :--- | :--- |
| **Reencares por agarre** | indicador directo de R1. Si pasa de ~1,5, la cinematica esta decidiendo la ronda |
| **Objetos perdidos en transporte** | mide R6, que no existe en la lista original porque la pinza no levanta |
| **Objetos descartados por confianza baja** | la regla "si el color es incierto no se recoge" tiene un coste; sin medirlo no se sabe si el umbral esta bien |
| **Discrepancias camara/TCS3472** | avisa de pose o umbrales malos antes de que sean penalizacion |
| **Tiempo en zona ciega por agarre** | cuanto de cada agarre se hace sin ver (R2) |
| **Error de reproyeccion vivo** | la homografia se desajusta si se toca el mastil; sin esto se degrada en silencio |
| **Edad del dato que origino cada consigna** | distingue "decidio mal" de "decidio con un dato viejo" |
| **Latencia del lazo y de la inferencia** | avisa si la red empieza a comerse el lazo de control |
| **Distancia minima al borde negro por ronda** | margen contra la falta que descalifica |
| **Entregados por color** | descubre un sesgo de clase antes de que lo descubra el jurado |

---

## 10. Preguntas pendientes, por prioridad

### Bloqueantes
1. **Las cinco preguntas que el reglamento publicado NO responde** (ver 0.1,
   donde esta el texto oficial). Hay que preguntarlas a la organizacion, al
   Ing. Roberto Di Michele:
   - a) ¿Cuantos objetos hay en la pista? Conte ~16-17 en tus fotos.
   - b) ¿Cuantos puntos vale cada objeto bien colocado?
   - c) **¿Cuanto resta exactamente la penalizacion por color equivocado?** Es
     la mas importante de las cinco: si resta menos de lo que suma un acierto,
     conviene arriesgar con objetos de color dudoso; si resta mas, la regla
     conservadora de 3.4 es la correcta. **Hoy estoy asumiendo que resta mas**,
     y es una suposicion mia, no un dato.
   - d) ¿Se permite **empujar o arrastrar** el objeto hasta su zona en vez de
     agarrarlo? Si se permite, hay una estrategia mucho mas simple y rapida que
     no necesita garra, y medio documento cambia.
   - e) ¿Como se combinan tiempo y efectividad para el puesto final, y cual es
     el criterio de desempate?
2. **¿El texto de 0.1 es el de la edicion 2026?** La pagina archivada todavia
   dice "Para este ano 2025" en otra modalidad. Confirmarlo antes de disenar
   sobre el.
3. **¿El robot cabe en 30 cm con la garra abierta?** (R11). Es de admision, no
   de rendimiento, y se cierra con una regla en cinco minutos.
4. ~~¿Reentrenamos en YOLOv8n?~~ **Decidido que si** (R3). El andamiaje esta en
   `red_objetos/`. Lo que falta de tu lado: exportar el dataset de Roboflow en
   formato YOLOv8 **con las clases en el orden del contrato**, y decirme donde
   se entrena (Colab, Roboflow o un equipo con CUDA) y donde vive el Hailo DFC,
   porque en esta maquina no hay ni GPU ni WSL.
5. **¿Hay piezas negras o neutras?** En la foto cenital dos parecen casi negras.
   Si existe un quinto tipo —o un objeto trampa que no debe recogerse— es una
   clase mas en el dataset y un caso mas en la FSM. El reglamento solo habla de
   "4 colores diferentes", asi que probablemente sean azules en sombra, pero
   conviene mirarlo en persona.
6. **¿El rombo toca los puntos medios de los lados?** Los 3 x 3 m ya estan
   confirmados por el reglamento (0.1), pero la forma interior no: el texto
   oficial solo dice "area de recoleccion por colores". Toda la geometria
   derivada en la seccion 0 (lado 2121 mm, 440 mm de subzona segura) cuelga de
   esa suposicion. Una medida con cinta lo cierra.
7. **¿El reparto de colores es fijo o sorteado?** De esto depende cuanto vale
   agrupar por color en la funcion de coste (3.4).

### Altas
8. **¿Los tres servos comparten el XL1509?** (R5). Se responde mirando el
   cableado; el consumo se mide en 1.3.
9. **Altura de la cintura del carrete contra altura de los dedos amarillos.**
   Es la cota que decide si la pinza agarra o resbala por encima (5.1).
10. **¿El carrete se puede arrastrar sin volcar?** (R6). Dos minutos de mano
   sobre la lona lo responden antes de escribir una linea.
11. **¿Cuando habra pista y objetos para una sesion de banco?** Ordena el
   calendario.
12. **¿Se puede ajustar el cabeceo de la camara en el mastil?** Si si, R2 tiene
    una salida barata; si esta fijo en Technic, hay que vivir con los 63 mm.
13. **¿La camara ve los dedos abiertos dentro del cuadro?** Define cuanto hay
    que ampliar `robot_mask_polygons_norm`.
14. ~~¿El dataset de Roboflow corresponde a esta camara?~~ **Auditado el
    07-11-2026 sobre el export `Uvm.v15i.yolov8`: no.** Son primeros planos de
    una pieza suelta tomados con telefono (372 de 386 imagenes con un solo
    objeto, mediana del 11,6 % del cuadro contra el ~0,1 % que ocupa a 2 m en
    pista), con las piezas del fondo sin etiquetar. Sirve para validar la
    cadena, no para competir. El detalle y que hacer, en
    [`red_objetos/README.md`](red_objetos/README.md).

### Medias
15. ¿Hay acceso fisico a la Pi 5 (monitor y teclado) mientras la VPN bloquee el
    SSH? Desbloquearia toda la fase 1.
16. ¿Se puede imprimir una cuadricula de calibracion en A3 o mayor? Habilita 2.1
    sin pista.
17. ¿La iluminacion del lugar de competencia es conocida? El dataset deberia
    cubrirla.
18. ¿Cuantas rondas de practica habra antes de competir?
19. Si el repositorio del equipo sera publico, ¿importa la AGPL-3.0 del modelo
    Roboflow 3.0?

---

## Resumen en una pagina

- **El reglamento oficial esta transcrito en 0.1** y confirma las premisas de
  partida (3 x 3 m, cuatro colores, cinco minutos, penalizacion por color
  equivocado). Anade dos cosas: el **tiempo es criterio de victoria**, asi que
  la ronda se cierra en cuanto no quede nada util; y el limite de **30 cm por
  lado extendido** hay que medirlo con la garra abierta, porque es de admision.
  Lo que no dice —cuanto resta la penalizacion y si se permite empujar— sigue
  siendo lo que mas puede mover la estrategia.
- **Lo mejor que el repositorio trae a este reto** no es la navegacion, sino
  tres piezas: la **homografia del suelo** con su error en milimetros, el
  **poligono de espacio libre** para separar "apoyado en la pista" de "reflejo",
  y la **cadena ONNX -> HEF para Hailo-8** con cuantizacion sobre imagenes
  reales. Las tres se copian y se adaptan.
- **La geometria de la pista es mas amable de lo que temia**: 440 mm de subzona
  segura en cada triangulo, objetos separados 25-30 cm y sin apilar. La entrega
  no va a ser el cuello de botella.
- **Hay un problema nuevo y serio con el modelo**: ninguna de las tres
  arquitecturas entrenadas tiene camino probado al AI HAT+. El dataset es
  excelente y se conserva; la arquitectura hay que cambiarla a YOLOv8n.
- **La garra es una pinza que arrastra, no una mano que levanta.** Eso cambia
  transporte, soltado y verificacion, y anade el riesgo de volcar el carrete.
- **Los dos riesgos que deciden el proyecto siguen siendo geometricos**: el
  radio de giro de 228-260 mm contra un agarre que pide milimetros, y los 63 mm de
  suelo ciego delante del parachoques.
- **Se puede empezar hoy, sin robot y sin pista**: barrido de cobertura de
  camara, reentrenamiento y compilacion del HEF, protocolo extendido con sus
  pruebas en CPython, FSM con percepcion simulada y funcion de coste.
- **Nada se mueve sin tu confirmacion de que pulsaste el boton de inicio.**
