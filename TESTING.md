# Pruebas

```sh
pip install '.[server,dev]'
ruff check .
ruff format --check .
python -m pytest -q
```

Define `MEDIARELAY_TEST_DB` con el DSN de una base PostgreSQL exclusiva de pruebas para ejecutar el contrato de autorización, pareado, conflictos, revocación y WebSocket. Las pruebas SQLite cubren duplicados, recuperación de trabajos y separación de destinos. La prueba WebDAV usa un transporte simulado para reconciliar una escritura ambigua. Ejecuta las pruebas físicas de [arquitectura](ARCHITECTURE.md) antes de dar por válida una cámara o radio específica.
