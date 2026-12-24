# Alcance y estado

| Área | Estado |
| --- | --- |
| Edge autónomo, persistencia SQLite, importación desde carpetas | Implementado con pruebas locales |
| Cola multidestino, reintentos, recuperación y controles por trabajo | Implementado con pruebas de recuperación |
| OpenCloud/WebDAV | Implementado con verificación de contenido y prueba de contrato simulada |
| Immich | Implementado a nivel de API; se requiere aceptación con instancia real |
| Cámaras PTP y Raspberry Pi | Adaptador CLI implementado; se requiere aceptación física por modelo |
| Wi-Fi, Ethernet y hotspot | Agente NetworkManager con radio asignada; se requiere matriz física |
| Cuentas, pareado, revocación, heartbeat, política versionada y auditoría | Implementado con pruebas sobre PostgreSQL |
| Docker, Portainer, Kubernetes y systemd | Artefactos de despliegue incluidos |
| Read opcional, S3, retención automática, miniaturas RAW, perfiles avanzados, OIDC | Pendiente |
| SIM, LTE/5G, GPS, UPS, ARMv7 | Pendiente |

Los modos de conexión, reglas y órdenes disponibles están documentados en [configuración](CONFIGURATION.md) y [API](API.md).
