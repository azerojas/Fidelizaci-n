# 0007. Fuentes de pago y emparejamiento

**Estado:** aceptada; los formatos de NotiPagos y de las apps de cobro están pendientes de confirmar

**Decisión.**

- Cada fuente es un adaptador de `PaymentSource`. El webhook valida, guarda y empareja en una sola transacción corta; los efectos en otros servicios salen por la outbox.
- Un pago se asigna solo si hay una única intención con el mismo local y monto, y ese pagador ya fue confirmado antes por la caja. En otro caso va a revisión.
- Los pagos de una fuente secundaria van siempre a revisión, porque pueden repetir uno de la principal.
- Las claves de los proveedores se guardan en Secret Manager. La base solo guarda el HMAC de la clave de la URL.
- NotiPagos queda apagado hasta definir `PAYMENTS_NOTIPAGOS_FORMAT` con pagos reales. Culqi queda apagado con `PAYMENTS_CULQI_ENABLED` y siempre vuelve a consultar la orden.

**Consecuencias.** La primera compra de cada cliente exige un toque en la caja. Es el costo de no confundir homónimos.
