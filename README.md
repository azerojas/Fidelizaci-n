# Plataforma de fidelización

"Tu cliente yapea y su sello llega solo."

## Estado

| Parte | Estado |
|---|---|
| `packages/service-kit` | Autenticación, outbox, inbox, idempotencia, límites, errores y telemetría |
| `services/loyalty` | Programas, sellos manuales y por pago, reversas, deudas, QR y canjes |
| `services/identity` | Negocios, sucursales, personal, dispositivos, clientes, consentimientos y sesiones |
| `gateway-bff`, PWA y panel | Pendientes de la fase 1 |
| `payments`, `booking`, `engagement`, Android, red e infraestructura | Fases 2 a 6 |

## Probar en local

Requiere Docker y [uv](https://docs.astral.sh/uv/).

```
uv sync --all-packages
uv run python scripts/dev.py init
docker build -f services/loyalty/Dockerfile -t fidelizacion/loyalty .
docker build -f services/identity/Dockerfile -t fidelizacion/identity .
docker compose up -d
uv run python scripts/dev.py demo
```

`loyalty` queda en http://127.0.0.1:8081/docs, `identity` en http://127.0.0.1:8082/docs y PostgreSQL en el puerto 5433. En local, los SMS y correos se imprimen en `docker compose logs identity`.

Si tu base local es anterior a `identity`, crea sus roles una vez:

```
docker compose exec db psql -U postgres -f /docker-entrypoint-initdb.d/identity.sql
```

## Comprobaciones

```
uv run pytest
uv run ruff check .
uv run mypy packages/service-kit/src services/loyalty/src services/identity/src
uv run python scripts/export_openapi.py
```

Las pruebas de integración levantan su propio PostgreSQL con Testcontainers.
