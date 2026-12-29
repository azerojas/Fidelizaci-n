# 0032. Aprobar Yape y Plin en caja

**Estado:** aceptada. Amplía 0029.

## Contexto

Un pago con Yape o Plin solo llegaba a la caja si había un lector conectado: NotiPagos o la app Android. iOS no deja leer los avisos de otras apps, así que un negocio que cobra con iPhone no podía sellar.

## Decisión

La caja aprueba cualquier aviso de pago del cliente, en efectivo o con billetera, después de comprobar que el dinero llegó. Funciona igual en Android y en iPhone. La lectura automática sigue siendo la vía principal donde se pueda; esta es el respaldo.

- Con un lector conectado, el aviso aparece en la caja después de un minuto. Antes, lo normal es que se confirme solo.
- Se muestra solo el último aviso de cada cliente. Al aprobarlo se cancelan los demás.
- Si el aviso automático llega después de aprobar a mano, se marca `DUPLICATE` y se une al pago aprobado con `repeats`. No da otro sello y cada aprobación absorbe uno solo.
- Si el pago automático ya llegó y espera revisión, no se puede aprobar el aviso: se confirma el pago.
- No se aprende el nombre de quien paga, porque la caja no lo ve aquí.
- Los adelantos de citas no se aprueban así.

Las rutas `/cash-requests` pasan a `/payment-requests`.

## Consecuencias

El sello depende de que el cajero revise el pago. Si aprueba sin mirar, regala un sello; queda en auditoría y se puede devolver. Si dos clientes pagan el mismo monto en los mismos minutos y uno se aprueba a mano, el aviso del otro puede quedar unido a esa aprobación; la caja también puede aprobarlo a mano.
