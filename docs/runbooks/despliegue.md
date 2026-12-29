# Primer despliegue

Nada de esto se ha ejecutado en la nube. Hazlo primero en staging.

1. Elige región, dominios y presupuesto. Crea un proyecto por entorno.
2. Aplica `infra/bootstrap` y copia `provider` y `service_account` a las variables del repositorio.
3. En `infra/environments/<entorno>`, ejecuta `terraform init -backend-config="bucket=<proyecto>-terraform"` y `terraform apply -target=module.platform.google_artifact_registry_repository.images -target=module.platform.google_sql_database_instance.main -target=module.platform.google_secret_manager_secret.secret`.
4. Publica las imágenes y anota sus digest.
5. Desde un equipo con acceso a la red privada, crea roles y bases siguiendo cada `services/*/bootstrap.sql`. **Cambia todas las contraseñas**: las del archivo son de desarrollo. Cloud SQL no entrega un superusuario, así que revisa los permisos de cada sentencia en staging.
6. Carga una versión de cada secreto de `secrets_to_fill`. Usa `?ssl=require` en las URL de la base.
7. Ejecuta `terraform apply` completo, luego los jobs `*-migrate` y apunta los dominios a `address`.
8. Comprueba el flujo de punta a punta antes de invitar a un negocio.

## Actualizar

Ejecuta el job de migración del servicio, despliega la revisión nueva sin tráfico y súbelo por partes. Si aumentan los errores, devuelve el tráfico a la revisión anterior.

## Más carga

Sigue este orden y mide antes de cada paso.

1. Revisa las consultas lentas en Query Insights.
2. Sube `max_instances` del servicio saturado. Las conexiones posibles son instancias × pools × 2: `identity` y `loyalty` tienen 3 pools y los demás 2. Con 3 instancias por servicio son 72, más unas 20 de publicadores y tareas. Quédate por debajo de `max_connections` (150).
3. Si no alcanza, sube `database_tier` y `max_connections` a la vez.
4. Separa `payments` y `loyalty` en otra instancia o agrega una réplica para informes.

Un 503 con `overloaded` indica que faltan instancias, no un fallo del código.

`otp_daily_cap` es el máximo de SMS por día. Al llegar, nadie más recibe códigos hasta el día siguiente: ajústalo a los registros esperados y al presupuesto.

## Restaurar la base

Clona la instancia a un punto en el tiempo con `gcloud sql instances clone --point-in-time`. Verifica saldos con `loyalty-reconcile` antes de cambiar las URL. Cronometra el ejercicio cada trimestre.
