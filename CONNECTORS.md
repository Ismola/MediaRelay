# Conectores

- **OpenCloud y WebDAV.** Usa la URL exacta del Space o colección y un token restringido. El conector crea las carpetas necesarias con WebDAV y escribe un archivo temporal y publica con `MOVE` y `Overwrite: F`. Con verificación descarga mediante streaming el objeto exacto y coteja SHA-256. Un conflicto con contenido distinto falla. Los archivos RAW y de vídeo se conservan como bytes.
- **Immich.** Configura una URL acabada en `/api` y una API key con `asset.upload`; para verificar concede también `asset.read`. Se usa el checksum SHA-1 del contrato de Immich y se coteja la metadata del identificador devuelto. Immich organiza su propia biblioteca.
- **Modos.** `PUSH_ONLY` exige confirmación del servidor. `PUSH_WITH_VERIFICATION` verifica el objeto específico y permite reconciliar resultados ambiguos. La navegación multimedia remota queda pendiente. Los reintentos actuales vuelven a emitir la carga completa.

## S3

Configura el endpoint HTTPS, bucket, región, ID de clave y clave secreta.
Concede `s3:PutObject` sobre el prefijo elegido y `s3:GetObject` si usas
verificación. La escritura usa `If-None-Match: *` y la verificación calcula
SHA-256 mediante streaming. El conector actual admite un PUT por objeto de
hasta 5 GB. Reintenta la carga completa. Multipart queda pendiente.

## Lectura opcional de OpenCloud o WebDAV

Server mantiene el explorador desactivado salvo que el operador monte un
archivo privado y configure `MEDIARELAY_READ_CONFIG`. Usa un token de
solo lectura por destino y concede salida de red únicamente hacia el
servicio indicado. La cuenta de correo identifica al usuario que tiene acceso.

```json
[
  {
    "id": "photos",
    "owner": "photographer@example.org",
    "url": "https://cloud.example.org/dav/spaces/<space-id>",
    "username": "reader",
    "secret": "<read-only-app-token>"
  }
]
```

El listado se consulta bajo demanda. Las descargas pasan por Server como
streaming, con `Cache-Control: no-store`, y los bytes permanecen fuera de la
base de datos y de los volúmenes del servidor. El servidor solo inicia
conexiones a URLs aprobadas por el operador. Los usuarios pueden navegar
referencias relativas a esos destinos.
