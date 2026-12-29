# 0030. Escanear abre la tarjeta

**Estado:** aceptada

## Contexto

Al escanear el QR del local, el cliente veía primero el formulario de pago. Si era nuevo no tenía tarjeta hasta su primer sello.

## Decisión

Escanear abre la tarjeta de ese negocio, y solo esa. Si el cliente no la tiene, `POST /me/cards` la crea en cero con el token de sucursal firmado por `identity`. Repetirlo no crea otra ni cambia el saldo.

## Consecuencias

`loyalty` guarda tarjetas en cero de quien escaneó y nunca compró. Si el negocio no tiene programa activo, se muestra un aviso en lugar de la tarjeta.
