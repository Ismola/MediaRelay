# Kubernetes

La plantilla base supone PostgreSQL externo y un Secret `mediarelay-db` con la clave `MEDIARELAY_DATABASE_URL`. Usa `kubectl apply -k deploy/kubernetes` en la namespace que corresponda. En Kubernetes sin Argo ejecuta primero el Job `mediarelay-migrate` y espera a que termine antes de publicar el servicio. Configura el hostname y TLS en una sobrecapa propia. La integración con Argo CD debe ejecutar el Job antes de reconciliar el Deployment.
