# 0024. Tres contenedores en local

**Estado:** aceptada

## Contexto

El entorno local usaba 22 contenedores: uno por servicio, publicador, migración, tarea y web. Era difícil de seguir para una sola persona.

## Decisión

En local hay tres: `db`, `backend` y `frontend`. `scripts/local_backend.py` aplica las migraciones y luego mantiene los procesos del backend; si uno cae, lo reinicia. `scripts/local_frontend.mjs` enciende las dos webs. Los puertos no cambian.

Los servicios siguen separados en el código y cada uno conserva su base y sus roles. El despliegue de 0012 y sus Dockerfiles no cambian.

## Consecuencias

Un cambio en cualquier servicio reconstruye y reinicia todo el backend. Los registros salen juntos en `docker compose logs backend`; el campo `service` los distingue. En local, los procesos comparten variables de entorno; en producción siguen aislados.
