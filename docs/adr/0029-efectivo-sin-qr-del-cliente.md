# 0029. Pago en efectivo sin QR del cliente

**Estado:** aceptada

## Contexto

Para sellar un pago en efectivo el cliente mostraba «Mi QR» y la caja lo escaneaba. Era un paso incómodo para los dos.

## Decisión

El cliente escribe el monto y toca «Pagué en efectivo». La caja de ese local ve el aviso y toca «Sí pagó, sellar» o «No pagó». Escanear el QR del local nunca basta para dar un sello, porque una foto de ese QR serviría desde cualquier parte.

El aviso es una intención de pago con `cash`. Al aprobarla se registra un pago en efectivo y sale `payment.matched`, así que valen los mismos límites, la devolución y las estadísticas. Vence a los 10 minutos, cada cliente tiene una sola por local y no se empareja con pagos de Yape o Plin.

Se quitan «Mi QR», el sello a mano de la caja y sus rutas en el gateway. El QR de canje sigue: entrega algo de valor y es de un solo uso.

## Consecuencias

La caja ya no puede regalar un sello de cortesía sin que el cliente avise un monto. La migración `0004` de payments solo agrega una columna.
