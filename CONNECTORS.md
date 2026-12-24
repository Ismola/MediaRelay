# Conectores

- **OpenCloud y WebDAV.** Usa la URL exacta del Space o colección y un token restringido. El conector crea las carpetas necesarias con WebDAV y escribe con `If-None-Match: *`. Con verificación descarga mediante streaming el objeto exacto y coteja SHA-256. Un conflicto con contenido distinto falla. Los archivos RAW y de vídeo se conservan como bytes.
- **Immich.** Configura una URL acabada en `/api` y una API key con `asset.upload`; para verificar concede también `asset.read`. Se usa el checksum SHA-1 del contrato de Immich y se coteja la metadata del identificador devuelto. Immich organiza su propia biblioteca.
- **Modos.** `PUSH_ONLY` exige confirmación del servidor. `PUSH_WITH_VERIFICATION` verifica el objeto específico y permite reconciliar resultados ambiguos. La navegación multimedia remota queda pendiente. Los reintentos actuales vuelven a emitir la carga completa.
