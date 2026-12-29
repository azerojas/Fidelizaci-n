# 0008. Reservas y adelantos

**Estado:** aceptada

**Decisión.** Una restricción `EXCLUDE` de PostgreSQL impide dos citas activas cruzadas en el mismo recurso. El adelanto es una saga: `booking` aparta el horario 10 minutos y pide el cobro; `payments` abre una intención y responde con `payment.matched`. Si el pago llega tarde y el horario sigue libre, se confirma; si no, se abre un caso de devolución.

**Consecuencias.** El dinero nunca pasa por la plataforma: el negocio devuelve por Yape o Plin y registra la devolución.
