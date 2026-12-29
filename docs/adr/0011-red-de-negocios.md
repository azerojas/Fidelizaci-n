# 0011. Red de negocios

**Estado:** implementada y apagada; no activar sin revisión legal y prueba de intrusión

**Decisión.** Vive dentro de `loyalty` para que el canje y la compensación compartan transacción. Cada acuerdo es bilateral, con valor por punto y límite de deuda. El canje cruzado crea dos asientos que suman cero, y un disparador diferido lo exige en la base. Usa un rol propio, `loyalty_network`, que solo ve acuerdos donde el negocio participa y, tras validar el acuerdo, la cuenta del emisor.

La deuda se salda fuera de la plataforma; solo el acreedor puede confirmar que recibió el dinero.

**Consecuencias.** `LOYALTY_NETWORK_ENABLED` está apagado por defecto y Terraform lo fija en `false` en todos los entornos. En local está encendido para las pruebas.
