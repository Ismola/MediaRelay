# MediaRelay

*Distributed media delivery*

> El desarrollo y las imágenes se publican desde dos repositorios independientes.
> Instala la aplicación para Raspberry Pi desde [MediaRelay Edge](https://github.com/Ismola/MediaRelay-Edge) y el panel central desde [MediaRelay Server](https://github.com/Ismola/MediaRelay-Server).
> Aquí puedes consultar el código y los lanzamientos anteriores.

MediaRelay Edge importa archivos de cámaras PTP y carpetas Linux. Conserva una copia local y envía los archivos directamente a OpenCloud, WebDAV, Immich o S3 con una cola persistente. MediaRelay Server administra dispositivos y políticas desde PostgreSQL. Edge puede operar de forma autónoma y conserva su configuración después de reiniciar.

## Primer uso

1. Prepara el directorio de datos y monta las fuentes en solo lectura. Usa el [stack de Edge](deploy/docker/edge.compose.yml) o el [instalador Linux](deploy/systemd/install.sh).
2. Abre la interfaz local e introduce el contenido de `access-token` del directorio de datos.
3. En **Destinos y reglas**, añade un destino y al menos una regla. El [formato de configuración](CONFIGURATION.md) incluye un ejemplo de OpenCloud.
4. Usa **Buscar archivos** para iniciar una importación manual. Comprueba el resultado en **Galería** y **Transferencias**.
5. Para administración remota, inicia [Server](DEPLOYMENT.md), genera un código en **Vinculación** y autorízalo en el panel central.

## Desarrollo

```sh
docker compose -f deploy/docker/dev.compose.yml up --build
```

Server escucha en `localhost:8080` y Edge en `localhost:8081`. Copia archivos de prueba a `tests/fixtures`. La composición de desarrollo incluye PostgreSQL desechable y habilita el registro local.

Consulta [arquitectura](ARCHITECTURE.md), [despliegue](DEPLOYMENT.md), [API](API.md), [seguridad](SECURITY.md) y [requisitos y alcance](REQUIREMENTS.md).
