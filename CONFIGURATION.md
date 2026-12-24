# Configuración

Edge acepta un JSON inicial en la ruta indicada por `MEDIARELAY_CONFIG`. La edición en la interfaz guarda la configuración en SQLite. El JSON exportado por la API omite claves y conserva la credencial existente si no cambia de usuario. Para rotarla, introduce una clave nueva.

```json
{
  "version": 1,
  "enable_ptp": true,
  "destinations": [
    {
      "id": "photos",
      "kind": "opencloud",
      "url": "https://cloud.example.org/dav/spaces/<space-id>",
      "username": "uploader",
      "secret": "<app-token>",
      "mode": "PUSH_WITH_VERIFICATION"
    }
  ],
  "rules": [
    {
      "destination": "photos",
      "extensions": ["nef", "jpg", "jpeg"],
      "path": "Photos/{year}/{month}/{checksum}/{original_filename}",
      "priority": 10
    }
  ]
}
```

Cada regla combina extensiones y orígenes mediante AND. Cualquier regla coincidente permite el destino. La mayor prioridad decide la ruta si coinciden varias reglas de un destino. Variables de ruta disponibles: `year`, `month`, `day`, `date`, `import_date`, `device_id`, `original_filename`, `extension`, `checksum` y `source`. Las fechas se basan en la importación UTC.

| Variable | Uso |
| --- | --- |
| `MEDIARELAY_STATE` | Directorio de datos de Edge |
| `MEDIARELAY_SOURCES` | Rutas de fuentes separadas por `:` |
| `MEDIARELAY_PTP` | Habilita PTP inicial cuando vale `1` |
| `MEDIARELAY_DATABASE_URL` | DSN de PostgreSQL para Server y migraciones |
| `MEDIARELAY_REGISTRATION` | `closed`, `invite` u `open` |
| `MEDIARELAY_INVITE` | Invitación para registro protegido |
| `MEDIARELAY_METRICS_TOKEN` | Credencial exclusiva del recolector de métricas |
