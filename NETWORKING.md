# Red y hotspot

El agente usa NetworkManager sobre una interfaz asignada. Consulta `nmcli device status` para elegirla. El socket privado de Unix delega tres operaciones: estado, listado de redes y alta de una red WPA-PSK. El agente usa dos comprobaciones HTTPS independientes y confirma la pérdida de conectividad antes de activar el hotspot. La Wi-Fi original se vuelve a activar cuando falla un cambio manual y había un perfil previo.

El hotspot predeterminado usa `192.168.50.1` y una clave aleatoria de instalación disponible al administrador en `/var/lib/mediarelay-network/hotspot-password`. Con una radio, reintentar una red conocida puede interrumpir brevemente el punto de acceso. Configura los intervalos en `/etc/mediarelay/network.env` con `MEDIARELAY_PROBE_INTERVAL` y `MEDIARELAY_WIFI_RETRY_INTERVAL`. Mantén Ethernet o acceso físico durante la configuración.
