# Diagnóstico

- **No aparece la cámara.** Comprueba `lsusb`, `gphoto2 --auto-detect`, permisos del grupo y que no exista otra sesión PTP. Reinicia la cámara tras cambiar permisos udev.
- **No se inicia la importación.** Comprueba extensiones, montaje de solo lectura y reserva de disco. Consulta el estado desde **Resumen**.
- **Transferencia fallida.** Verifica la URL exacta, el permiso de escritura y el permiso de verificación del destino. Corrige el token y usa **Reintentar**.
- **Server fuera de línea.** Comprueba `/readyz`, migración, PostgreSQL y el upgrade WSS de la ruta pública. Edge sigue operando con la configuración local.
- **Cambio Wi-Fi fallido.** Usa Ethernet y `journalctl -u mediarelay-network`. Detén el agente y reactiva un perfil válido mediante NetworkManager si se requiere recuperación manual.
