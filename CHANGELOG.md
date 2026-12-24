# Changelog

## 0.2.0

- Panel visual por Raspberry Pi con estado de conexión, actividad de transferencias y capacidad. Una misma cuenta administra varios dispositivos.
- Configuración remota persistente y modo de hotspot permanente o automático. Edge aplica la revisión al reconectar.
- Importación PTP por streaming con confirmación de copia y recuperación de huellas antiguas. OpenCloud reintenta el posprocesamiento HTTP 425 sin reenviar la carga.

- Reglas con alternativas, prioridades, exclusión y confirmación. Edge permite simular la ruta sin encolar trabajos.
- Galería filtrable con envío de archivos seleccionados y miniaturas locales a demanda. Metadatos de cámara locales cuando están disponibles.
- Cuota del catálogo y persistencia de la identidad de destinos para proteger los trabajos en cola.
- Cargas S3 multipartes con reanudación tras interrupción o reinicio. Pausa entre partes y limpieza de cargas canceladas.

## 0.1.1

- Corrige el orden de arranque de montajes USB registrados en systemd.
- Mantiene la importación PTP cuando la cámara no proporciona un resumen y muestra los fallos de lectura en Edge.

## 0.1.0

- Fundaciones de Edge y Server, importación desde carpetas y adaptador PTP, catálogo SQLite y transferencias directas.
- Adaptadores OpenCloud, WebDAV, Immich y S3, reglas de extensión y soporte para varios destinos.
- Protocolo v1 de cuentas, pareado, heartbeat, revisión de políticas y órdenes.
- Lectura opcional de OpenCloud/WebDAV autorizada por cuenta, con descargas por streaming.
- Interfaces web locales, Compose, Portainer, systemd y guías de Kubernetes.
