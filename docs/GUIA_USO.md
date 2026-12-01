# Guía de Operación, Despliegue y Calibración

## 1. Conexión con la Raspberry Pi 5
- Host actual: `pi@192.168.0.115`
- Llave SSH en Windows: `-i "$HOME\.ssh\id_ed25519_wro"`
- Carpeta en la Pi 5: `~/PR1/src/pi5/recoleccion_uvm/` (Pi 5) y `~/PR1/src/pico/` (Pico 2)

## 2. Sincronizar cambios (siempre editar primero en local)

### Archivos de la Pi 5
```powershell
scp -i "$HOME\.ssh\id_ed25519_wro" `
  src\pi5\hsv_uvm.json `
  src\pi5\prueba_recoleccion_opencv.py `
  src\pi5\vision_opencv.py `
  src\pi5\vision_hailo.py `
  src\pi5\enlace_uvm.py `
  pi@192.168.0.115:~/PR1/src/pi5/recoleccion_uvm/
```

### Firmware de la Pico 2 (flasheo seguro con respaldo automático)
```powershell
scp -i "$HOME\.ssh\id_ed25519_wro" src\pico\main.py pi@192.168.0.115:~/PR1/src/pico/main.py
ssh -i "$HOME\.ssh\id_ed25519_wro" pi@192.168.0.115 'bash ~/PR1/src/pico/deploy_pico.sh'
```
> Si alguna vez se usa `mpremote` manualmente, ejecutar siempre `bash ~/PR1/src/pico/deploy_pico.sh --reiniciar` al terminar para sacar la Pico 2 del raw REPL.

## 3. Comandos de ejecución en la Pi 5

### Chequeo estático de visión (sin mover motores)
```bash
cd ~/PR1/src/pi5/recoleccion_uvm
python3 prueba_recoleccion_opencv.py --modo solo_vision --detector hailo --segundos 5 --guardar-muestra /tmp/muestra.jpg
```

### Prueba de 4 bloques (1 por color) con grabación
```bash
cd ~/PR1/src/pi5/recoleccion_uvm
python3 -u prueba_recoleccion_opencv.py \
  --modo recoleccion --detector hailo --entrega zona_color \
  --por-color 1 --auto --grabar /tmp/corrida.mp4
```

### Ronda oficial de competencia (16 bloques = 4 por color, botón físico GP21)
```bash
cd ~/PR1/src/pi5/recoleccion_uvm
python3 -u prueba_recoleccion_opencv.py \
  --modo recoleccion --detector hailo --entrega zona_color --por-color 4
```

### Parada de emergencia (STOP)
- Navegador en Pi 5: `http://192.168.0.115:8085/` (botón rojo o tecla `Espacio` / `Esc`).
- Desde PowerShell: `Invoke-RestMethod -Method Post -Uri "http://192.168.0.115:8085/stop"`

## 4. Exportar video compatible con WhatsApp (H.264)
OpenCV graba en `mp4v`; para enviarlo por WhatsApp convertir con `ffmpeg`:
```powershell
scp -i "$HOME\.ssh\id_ed25519_wro" pi@192.168.0.115:/tmp/corrida.mp4 .\corrida.mp4
ffmpeg -y -i .\corrida.mp4 -c:v libx264 -pix_fmt yuv420p -movflags +faststart -crf 23 .\corrida_wsp.mp4
```

## 5. Recalibración rápida del sensor de color TCS3472
Si cambia drásticamente la iluminación del coliseo de competencia:
1. Colocar el sensor sobre cada superficie (`BLANCO`, `NEGRO`, `ROJO`, `VERDE`, `AZUL`, `AMARILLO`) y leer `C, R, G, B, H, S` con `mpremote`.
2. Ajustar los rangos en `TCS3472.obtener_color()` dentro de `src/pico/main.py` (manteniendo `AZUL` antes que `NEGRO`).
3. Desplegar con `bash ~/PR1/src/pico/deploy_pico.sh`.

## 6. Reentrenamiento del modelo Hailo-8 (si se agregan fotos nuevas)
1. Etiquetar con contrato de clases `0: objeto_amarillo, 1: objeto_verde, 2: objeto_rojo, 3: objeto_azul`.
2. Entrenar YOLOv8n (`640x640`, 120 épocas) en Colab y exportar `objetos_v0.onnx`.
3. Compilar en WSL (`~/hailo_venv`, Hailo DFC `3.34.0`) calibrando con ~256 imágenes reales a `objetos_v0.hef` (`hailo8`, 26 TOPS) y copiar a `src/pi5/red_objetos/objetos_v0.hef`.

## 6. Autoinicio en la Raspberry Pi 5 (`systemd`)

El servicio [`src/pi5/systemd/uvm-robot.service`](../src/pi5/systemd/uvm-robot.service) arranca el robot automáticamente al encender la Pi 5 (esperando el botón físico `GP21` con el LED parpadeando) y se rearma solo al terminar cada ronda:

```bash
# Instalar y habilitar en la Pi 5
sudo cp src/pi5/systemd/uvm-robot.service /etc/systemd/system/uvm-robot.service
sudo systemctl daemon-reload
sudo systemctl enable --now uvm-robot.service

# Ver estado y log en vivo
systemctl status uvm-robot.service
tail -f /home/pi/logs/uvm_robot.log

# Detener temporalmente para pruebas manuales por SSH
sudo systemctl stop uvm-robot.service
```
