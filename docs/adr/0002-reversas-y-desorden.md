# 0002. Reversas, desorden y deudas

**Estado:** aceptada

**Contexto.** Pub/Sub puede repetir y desordenar eventos: la devolución de un pago puede llegar antes que su emparejamiento, o después de canjear el premio.

**Decisión.**

- Los eventos de un mismo pago se serializan con un bloqueo por transacción.
- Toda devolución deja una marca en `voided_source`; un emparejamiento posterior no suma.
- La reversa descuenta hasta llegar a cero. El resto queda en `loyalty_debt` para revisión del negocio.
- La devolución es total. Una parcial requiere una versión nueva de `payment.refunded`.

**Consecuencias.** El saldo nunca es negativo y el resultado no depende del orden de llegada. Las deudas se consultan en `GET /v1/debts`; resolverlas aún no tiene ruta.
