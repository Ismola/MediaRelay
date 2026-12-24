# Hardware

Edge descubre cámaras mediante `gphoto2 --auto-detect` y abre sesiones por puerto USB de forma secuencial. Para cámaras reconocidas, instala la regla udev y monta el bus USB en el contenedor. Los medios masivos se montan por el anfitrión y se pasan como carpetas de solo lectura. Usa otro directorio para el estado y los archivos verificados.

La prueba inicial se dirige a Raspberry Pi 4B ARM64, Nikon D3000, JPEG y NEF. El funcionamiento simultáneo de capturas manuales y PTP depende de la cámara. Habilita importación manual cuando la sesión automática interrumpa el disparo.
