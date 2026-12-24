# API v1

Ambos servicios exponen `/openapi.json`, `/healthz` y `/readyz`. Las operaciones HTTP que escriben usan JSON. Usa `Authorization: Bearer <token>` para solicitudes autenticadas.

Edge acepta su clave local en `/api/v1/status`, `/import`, `/assets`, `/jobs`, `/settings`, `/link` y `/network` bajo el mismo prefijo v1. Server expone cuentas y sesiones, listado y revocación de dispositivos, configuración deseada, órdenes y auditoría. La aprobación de pareado pertenece a una cuenta; la credencial individual se conserva en Edge.

El protocolo WSS comienza con el mensaje de telemetría v1. El servidor responde con revisión, política, conflicto y órdenes pendientes. Edge confirma las órdenes por identificador. La política deseada se aplica cuando no hay conflictos. Los ajustes locales pendientes usan la última revisión conocida para detectar ediciones concurrentes. Si la revisión diverge, el usuario puede aplicar la política remota desde Edge. Las órdenes iniciales son `camera.scan` y `sync.retry`, con identificador de idempotencia y caducidad. La ruta REST `/api/v1/device/heartbeat` usa el mismo esquema.

El explorador de Server usa `GET /api/v1/read` para destinos aprobados,
`GET /api/v1/read/{id}?path=...` para listar y
`GET /api/v1/read/{id}/download?path=...` para transferir un original por
streaming. Cada operación exige la sesión del propietario configurado.
