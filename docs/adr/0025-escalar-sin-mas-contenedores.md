# 0025. Escalar sin más contenedores

**Estado:** aceptada

## Contexto

Se midió `/c/v1/home` con 100 000 clientes, 2 millones de movimientos y 2 millones de pagos. El gateway atendía 101 solicitudes por segundo con 10 a la vez, pero solo 15 con 160: el cliente HTTP gastaba la CPU repartiendo conexiones. El informe de clientes de un negocio con un millón de pagos tardaba 1,4 s. `outbox`, `inbox` y `rate_limit` crecían sin límite.

## Decisión

- **Gateway.** `httpx` usa el transporte de `aiohttp`. Los reintentos esperan un tiempo al azar.
- **Sobrecarga.** Cada proceso atiende hasta 200 solicitudes a la vez; las demás reciben 503 con `Retry-After`. Lo mismo ocurre si no queda conexión libre a la base. Ese 503 no abre el circuit breaker: el servicio está vivo.
- **Procesos.** Los servicios no guardan estado entre solicitudes, así que se multiplican. En local, `BACKEND_WORKERS` decide cuántos hay por servicio. `payments` usa uno porque sus claves locales viven en memoria.
- **Informes.** Leen solo la ventana pedida. `customer_stats.visits` dice si alguien es nuevo, sin recorrer su historial.
- **Limpieza.** Se borra por lotes de 2000 y cada lote confirma aparte: `outbox` publicada a los 7 días, `inbox` a los 30 y `rate_limit` a los 2. La base impide borrar un evento sin publicar. `audit_log` no se toca.
- **`rate_limit` no se registra en el WAL.** Es un contador temporal.
- **Webs.** El sondeo varía al azar, se detiene cuando el servidor lo pide y se reanuda al volver a la pestaña. La portada del cliente pide solo las tarjetas y completa el resto una vez por minuto, o cada 20 segundos si el cliente acepta ofertas cercanas, que duran 15 minutos.
- **Límites por IP.** Suben para códigos y accesos, porque muchos celulares comparten la IP de su operadora. Los límites por teléfono y por correo no cambian.

## Descartado

Redis, PgBouncer, réplicas y particiones: las mediciones no los justifican y añaden piezas que operar. Tablas de resumen para los informes: contar personas distintas no se puede sumar entre periodos.

## Consecuencias

- Tras una caída de PostgreSQL los contadores vuelven a cero, incluido el tope diario de SMS.
- `inbox` debe conservar más días que Pub/Sub, incluidas las colas de fallidos (14 días). No reproceses a mano un evento de más de 30 días.
- El total de conexiones es procesos × pools × `POOL_SIZE`. Antes de subir `max_instances`, compáralo con `max_connections`.
- Citas y avisos pueden tardar hasta un minuto en refrescarse en la portada de quien no usa ofertas cercanas.
