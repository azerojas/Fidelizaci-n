# Operación de loyalty

## Diferencia de saldo

`python -m loyalty.reconcile` compara cada saldo con su libro. Prográmalo a diario. Termina con código 1 y registra `balance_mismatch` con la cuenta afectada.

1. Pausa los canjes del negocio afectado.
2. Compara `loyalty_account.balance` con la suma de `loyalty_ledger.delta`.
3. Usa `audit_log` y `correlation_id` para hallar el origen.
4. Corrige con un movimiento `ADJUST`. Nunca edites ni borres filas del libro.

## Outbox atrasada

La métrica `loyalty.outbox.age` indica los segundos del evento más antiguo sin publicar. Alerta sugerida: más de 60 s durante 5 min.

1. Busca `outbox_publish_failed` en los registros.
2. Revisa Pub/Sub y los permisos de la cuenta del publicador.
3. Al recuperarse, `python -m loyalty.publisher` continúa sin pérdida. Puede repetir eventos; los consumidores deben ser idempotentes.

## Evento en la cola de fallidos

`/internal/events` responde 422 ante un evento inválido o una versión desconocida. Corrige el productor o despliega el consumidor compatible y reprocesa el mensaje; repetirlo es seguro.

## Reversión

Vuelve a la revisión anterior de Cloud Run. Las migraciones siguen expandir, migrar y contraer, así que no se revierte la base. El `downgrade` de `0001` borra todos los datos y solo sirve en desarrollo.
