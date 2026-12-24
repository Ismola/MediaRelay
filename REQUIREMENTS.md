# Alcance y estado

| Área | Estado |
| --- | --- |
| Edge autónomo, persistencia SQLite, importación desde carpetas | Implementado con pruebas locales |
| Cola multidestino, reintentos, recuperación y controles por trabajo | Implementado con pruebas de recuperación |
| OpenCloud/WebDAV | Verificado con OpenCloud aislado, incluido el caso de colisión |
| Immich | Verificado con Immich aislado; falta aceptación en la instancia objetivo |
| Cámaras PTP y Raspberry Pi | Adaptador CLI implementado; se requiere aceptación física por modelo |
| Wi-Fi, Ethernet y hotspot | Agente NetworkManager con radio asignada; se requiere matriz física |
| Cuentas, pareado, revocación, heartbeat, política versionada y auditoría | Implementado con pruebas sobre PostgreSQL |
| S3 compatible | Verificado contra MinIO aislado con escritura condicional, SHA-256 y reanudación multipart |
| Galería local y reglas | Filtros, miniaturas JPEG a demanda, envío manual, simulación y confirmación |
| Cuota del almacenamiento | Límite del catálogo, reserva física y conservación de originales |
| Docker, Portainer, Kubernetes y systemd | Artefactos de despliegue incluidos |
| Lectura opcional de OpenCloud/WebDAV | Implementada, desactivada por defecto y cubierta por contrato simulado |
| Read para Immich y S3, retención automática, miniaturas RAW, perfiles avanzados, OIDC | Pendiente |
| SIM, LTE/5G, GPS, UPS, ARMv7 | Pendiente |

Los modos de conexión, reglas y órdenes disponibles están documentados en [configuración](CONFIGURATION.md) y [API](API.md).
