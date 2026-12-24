# Despliegue

## Docker y Portainer

En Edge, prepara un directorio con UID/GID 10001, uno de fuentes con permisos de lectura, y `/run/mediarelay-network` para el agente opcional. En Portainer crea un stack Git con `deploy/docker/edge.compose.yml` y configura `MEDIARELAY_ROOT` y `MEDIARELAY_SOURCE_DIR`. Para registrar unidades USB por UUID, consulta [Hardware](HARDWARE.md). En Portainer 2.45 o posterior, configura el intervalo en **Sources**, en la fuente Git asociada al stack. Usa un webhook o un intervalo de GitOps con *Re-pull image* y *Force redeployment* para seguir una etiqueta móvil. Para rollback, configura `MEDIARELAY_EDGE_IMAGE` con un digest anterior compatible. Copia el directorio de estado con Edge detenido o usa la API de backup de SQLite y copia los blobs asociados.

Server usa [server.compose.yml](deploy/docker/server.compose.yml) y un PostgreSQL ya provisionado. Sitúa delante un proxy HTTPS que mantenga `Upgrade` y las conexiones WebSocket. Configura la invitación solo en un gestor de secretos o en Portainer.

## Linux nativo

En Debian compatible, ejecuta `sudo deploy/systemd/install.sh edge [interfaz-wifi]`. El modo `network` instala solo los componentes host para el Edge de Docker. Actualiza con el mismo instalador desde un commit o tag revisado. Para detener y retirar la instalación, deshabilita las unidades con `systemctl disable --now`, retira los archivos de unidad y ejecuta `systemctl daemon-reload`. Los datos y las credenciales se conservan en `/var/lib/mediarelay`, `/var/lib/mediarelay-network` y `/etc/mediarelay`.

## Kubernetes

Mantén la base de datos en el servicio PostgreSQL ya disponible. Crea una base y rol de mínimo privilegio exclusivos y configura un Secret con `MEDIARELAY_DATABASE_URL`. Usa el mismo digest de Server para Deployment y Job de migración, con migración anterior al rollout. Monta un proxy TLS o Gateway API y aplica políticas de red acordes a sus namespaces. Consulta [la plantilla](deploy/kubernetes/README.md).
