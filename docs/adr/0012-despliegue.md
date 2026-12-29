# 0012. Despliegue en Google Cloud

**Estado:** propuesta; Terraform valida, pero no se ha aplicado en ningún proyecto

**Decisión.** Un balanceador HTTPS recibe todo. `/api/` va al gateway y el resto a cada web. Los servicios internos solo aceptan tráfico interno con IAM. Los publicadores de la outbox son worker pools de Cloud Run con una instancia; las tareas periódicas son jobs con Cloud Scheduler. La base no tiene IP pública. Los valores de los secretos no pasan por Terraform.

**Consecuencias.** Hay cinco procesos siempre encendidos. Confirma en la región elegida la disponibilidad de worker pools y PostgreSQL 18, y calcula el costo antes de aplicar.
