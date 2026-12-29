# Plataforma de fidelización

"Tu cliente yapea y su sello llega solo."

## Partes

| Parte | Qué hace |
|---|---|
| `apps/customer-pwa` | Tarjetas, pagos, premios, citas y avisos del cliente |
| `apps/business-panel` | Panel del negocio y modo caja |
| `apps/payment-listener-android` | Lee avisos de pago en el celular del negocio |
| `services/gateway-bff` | Única entrada pública; sesión en cookies |
| `services/identity` | Negocios, personal, cajas, clientes y consentimientos |
| `services/loyalty` | Programas, sellos, canjes y red de negocios |
| `services/payments` | Detección y emparejamiento de pagos |
| `services/booking` | Agenda, adelantos y lista de espera |
| `services/engagement` | Promociones, avisos y Web Push |
| `packages/service-kit`, `packages/ui` | Piezas comunes de servicios y web |
| `infra` | Terraform para Google Cloud |

## Qué falta para operar

- NotiPagos, Culqi y las apps de cobro usan formatos sin confirmar; están apagados o vacíos.
- Los códigos salen por WhatsApp y correo si los configuras; sin eso van a la consola en local, y en producción `identity` no arranca. Terraform aún no carga esos datos. Ver `docs/runbooks/mensajes.md`.
- Terraform está validado, pero nunca se aplicó. Ver `docs/runbooks/despliegue.md`.
- La red de negocios está apagada fuera de local. Ver `docs/runbooks/red.md`.
- El texto de privacidad es un borrador.
- Riesgos abiertos: `docs/threat-model/README.md`.

## Probar en local

Requiere Docker, [uv](https://docs.astral.sh/uv/) y Node 24.

```
uv sync --all-packages
uv run python scripts/dev.py init
docker compose up -d --build
```

Son tres contenedores: `db`, `backend` (todos los servicios, sus publicadores, las tareas periódicas y las migraciones) y `frontend` (las dos webs). Tras cambiar código, repite `docker compose up -d --build`. Si falla con `invalid file request`, la carpeta está en OneDrive: mueve el proyecto fuera. Cada servicio usa dos procesos; con `BACKEND_WORKERS=1` en `.env` gasta menos memoria.

| Dirección | Qué es |
|---|---|
| http://localhost:3001/registro | Registra un negocio |
| http://localhost:3000 | App del cliente |
| http://localhost:8090 | Gateway |

`uv run python scripts/dev.py cuenta` crea un negocio y un cliente con sellos, y muestra sus accesos. `uv run python scripts/dev.py codigo` muestra los códigos para entrar con ellos. Para entrar sin códigos en local, pon `IDENTITY_SKIP_CODES=true` en `.env.identity` y ejecuta `docker compose up -d backend`; apágalo antes de `npm run e2e`. Los demás códigos por SMS y correo aparecen en `docker compose logs backend`. `scripts/local_pubsub.py` reemplaza a Pub/Sub.

### Probar en el teléfono

`uv run python scripts/dev.py telefono` abre dos direcciones HTTPS temporales, una para el cliente y otra para el negocio, y activa los códigos. Cambian cada vez y dejan de funcionar al apagar el equipo. Ciérralas con `uv run python scripts/dev.py telefono --apagar`. Las redes de empresa suelen bloquear el túnel; usa la de tu casa o los datos del celular. Para recibir los códigos por WhatsApp y correo, sigue `docs/runbooks/mensajes.md`.

Si el puerto 3001 está ocupado, pon `PANEL_PORT=3002` en `.env`, cambia también cada 3001 en `GATEWAY_ALLOWED_ORIGINS` de `.env.gateway` y ejecuta `docker compose up -d`.

### Simular pagos, clientes cerca y datos de muestra

| Comando | Qué hace |
|---|---|
| `uv run python scripts/dev.py pago --monto 12.50 --nombre "Ana Ruiz"` | Conecta NotiPagos a la cuenta de demostración y envía un pago firmado, como lo haría el proveedor |
| `uv run python scripts/dev.py cerca --clientes 5` | Pone clientes de prueba a menos de 300 metros del local durante 15 minutos |
| `uv run python scripts/dev.py datos` | Llena la cuenta de demostración con clientes, pagos, citas, promociones y negocios ficticios. Repetirlo los renueva |
| `uv run python scripts/dev.py limpiar` | Quita solo esos datos ficticios |

`pago` usa un formato inventado, `PAYMENTS_NOTIPAGOS_FORMAT` en `.env.payments`, hasta conocer el real. Para que un pago selle solo, toca antes «Estoy pagando» en la app del cliente con el mismo monto. El primero de cada cliente lo confirma la caja. Ver `docs/runbooks/payments.md`.

Si tu base local es anterior a algún servicio, ejecuta `docker compose up -d db`, luego `uv run python scripts/dev.py roles` y después `docker compose up -d`.

## Comprobaciones

```
uv run pytest
uv run ruff check .
uv run mypy packages/service-kit/src services/*/src
uv run python scripts/export_openapi.py
npm ci
npm run typecheck
npm test
npm run e2e --workspace @fidelizacion/e2e
uv run python tests/load/payments.py
```

Las pruebas de integración levantan su propio PostgreSQL. Las dos últimas necesitan el entorno local encendido.
