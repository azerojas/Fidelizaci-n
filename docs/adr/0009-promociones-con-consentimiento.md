# 0009. Promociones con consentimiento

**Estado:** aceptada

**Decisión.** `engagement` mantiene su propia copia de compras, saldos y consentimientos a partir de eventos. El consentimiento se revisa al enviar, no al programar. Hay un máximo de dos promociones por semana y cliente, y solo salen entre las 9 y las 20 horas de Lima. El grupo de control del 10% es opcional, y el efecto se muestra desde 30 clientes de control.

**Consecuencias.** No existe el segmento de cumpleaños porque no se pide esa fecha. Web Push solo acepta los servidores de los navegadores conocidos.
