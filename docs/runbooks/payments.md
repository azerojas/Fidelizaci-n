# Operación de payments

## Probar NotiPagos en local

1. `uv run python scripts/dev.py init` agrega un formato de prueba a `.env.payments`; aplica el cambio con `docker compose up -d backend`.
2. En la app del cliente, toca «Estoy pagando» y escribe un monto.
3. `uv run python scripts/dev.py pago --monto <el mismo monto>` envía el aviso firmado.
4. Míralo en el panel, en Pagos.

Las claves locales viven en memoria. Si `backend` se reinicia, el comando vuelve a conectar la vía.

## Activar NotiPagos

El formato de prueba no es el del proveedor: no hay documentación pública que lo confirme. Pídele a NotiPagos su especificación de webhooks y sigue estos pasos.

1. Haz pagos de prueba de Yape y Plin y guarda el cuerpo y las cabeceras reales sin datos de terceros.
2. Define `PAYMENTS_NOTIPAGOS_FORMAT` con los nombres de los campos.
3. Agrega esos ejemplos a las pruebas y despliega en staging.

## Celular sin señal

La alerta sale si un celular lleva más de 3 horas sin comunicarse. Revisa que tenga internet, que la app conserve el permiso de avisos y que la batería no la restrinja. Mientras tanto, la caja aprueba los avisos de los clientes en «Pagos por aprobar».

## Muchos pagos sin emparejar

1. Comprueba si cambió el texto del aviso o el formato del proveedor.
2. Compara el monto y la hora con las intenciones del mismo local.
3. No cambies las reglas de emparejamiento para ocultar el problema.

## Reversión

Vuelve a la revisión anterior de Cloud Run. `0002` solo agrega una columna y `0003`, índices y permisos; ambas son compatibles con el código previo.
