# 0017. Ofertas a clientes cercanos

**Estado:** aceptada. Falta la revisión legal antes de usarla fuera de local.

## Contexto

Se pidió que el dueño vea cuándo hay clientes a una distancia de 200 a 300 metros y que pueda mandarles una oferta. La ubicación es un dato personal y las aplicaciones web no la reciben con la app cerrada.

## Decisión

- Es un permiso aparte del de promociones, por negocio y apagado al inicio. Cada cambio queda registrado como `consent.changed.v1` con propósito `LOCATION`.
- El celular envía su posición al abrir la app y cada 3 minutos mientras está visible. Se descarta si el error supera 200 metros.
- `engagement` calcula la distancia a cada local, la redondea a 25 metros y guarda solo eso. Las coordenadas no se guardan ni se registran.
- «Cerca» significa a 300 metros o menos en los últimos 15 minutos. Después no cuenta y se borra.
- El dueño ve cuántos hay a 200 y a 300 metros, nunca quiénes. Si hay uno o dos, ve «1-2».
- La oferta usa el segmento `NEARBY`: sale enseguida, no se programa y caduca a los 15 minutos. Siguen valiendo el consentimiento de promociones, el máximo de dos por semana y el horario de 9 a 20.

## Consecuencias

No detecta a quien pasa con la app cerrada; eso pide una app nativa con ubicación en segundo plano. Los navegadores solo dan la ubicación con HTTPS, salvo en `localhost`. Una computadora suele dar una posición poco exacta. El dueño puede sospechar quién es si solo hay una persona a la vista.
