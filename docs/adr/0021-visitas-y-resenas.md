# 0021. Quiénes vienen y reseñas en Google

**Estado:** aceptada. Cambia los colores neutros de 0020.

## Contexto

Se pidió un tablero para saber quiénes vienen, quiénes no y quiénes siguen viniendo, y un «Puntúanos» que lleve a dejar estrellas en Google Maps. También se pidió quitar los grises.

## Decisión

- **Visita:** una compra con la tarjeta. `payment_record.paid_at` guarda su fecha. En las filas anteriores se toma del UUIDv7 del pago.
- **Grupos:** cada cliente está en uno solo, según su última compra y un periodo de 7, 30 o 90 días: nuevo, sigue viniendo, se está alejando (hasta el doble del periodo), dejó de venir y aún no compra. Las devoluciones y los clientes borrados no cuentan.
- **Nombres:** el panel los pide a `payments` con `GET /payers`, solo para dueño y administrador. Es el nombre corto del último pago y se borra a los 30 días como hasta ahora. `engagement` no guarda nombres.
- **Reseñas:** el dueño pega el enlace de cada local. Solo se aceptan direcciones HTTPS de Google Maps, para que el botón no lleve a otro sitio. Lo ve quien ya compró, sin preguntarle antes si quedó contento y sin premio, porque Google prohíbe ambas cosas.
- **Color:** los neutros son azules; los encabezados de tabla son azul oscuro. El color de tarjeta `graphite` conserva su valor y se muestra como «Azul noche».

- **Lugar:** el tablero es el inicio del panel, junto con los pagos por confirmar, los clientes cerca, los últimos pagos y las citas de hoy.

## Consecuencias

Quien paga en efectivo y no recibe su sello por un pago no figura como visita. El nombre puede ser de otra persona si alguien paga por el cliente. El sistema no sabe si la reseña se publicó ni con cuántas estrellas.
