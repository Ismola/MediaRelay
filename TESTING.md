# Pruebas

```sh
pip install '.[server,dev,edge]'
ruff check .
ruff format --check .
python -m pytest -q
```

Define `MEDIARELAY_TEST_DB` con el DSN de una base PostgreSQL exclusiva de pruebas para ejecutar el contrato de autorización, pareado, conflictos, revocación y WebSocket. Las pruebas SQLite cubren duplicados, recuperación de trabajos y separación de destinos. El adaptador PTP también se prueba con una lista simulada de la D3000 que incluye JPEG y NEF. La prueba WebDAV usa un transporte simulado para reconciliar una escritura ambigua. Ejecuta las pruebas físicas de [arquitectura](ARCHITECTURE.md) antes de dar por válida una cámara o radio específica.

## Aceptación ejecutada

- Raspberry Pi 4B ARM64, Portainer y Docker. Importación de un PNG generado,
  comprobación SHA-256, reinicio de contenedor y persistencia de identidad y
  archivo. Reinicio de la Pi con recuperación automática del stack.
- Lector USB exFAT. Montaje de solo lectura y propagación al contenedor activo
  al desmontar y volver a montar. Se importaron 22 archivos multimedia.
- Punto de acceso WPA2 activado con pérdida simulada de conectividad. Un
  segundo equipo obtuvo DHCP y accedió a Edge por el hotspot. Se restauró la
  conectividad y el perfil Wi-Fi original.
- Server en Kubernetes con PostgreSQL 17.10. Vinculación física mediante WSS
  público, heartbeat, confirmación de orden y revocación.
- OpenCloud 8.0.1 aislado. Carga, reintento, verificación, colisión sin
  sobrescritura y listado de lectura opcional.
- Immich 3.2.4 aislado. Carga, comparación de checksum y deduplicación.
- MinIO RELEASE.2025-09-07T16-13-09Z aislado. PUT condicional, verificación
  SHA-256 y conservación del objeto ante una colisión.

La Nikon D3000 se enumeró mediante USB y PTP. La primera sesión listó
siete JPEG y siete NEF antes de la desconexión USB. Continúa la validación
de la importación de cámara y quedan pendientes las escrituras con
credenciales de prueba en las instancias objetivo de los destinos.
