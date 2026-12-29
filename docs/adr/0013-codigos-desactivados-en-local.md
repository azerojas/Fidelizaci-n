# 0013. Códigos desactivados solo en local

**Estado:** aceptada

## Contexto

Aún no hay proveedor de SMS ni de correo, y pedir los códigos en cada prueba local estorba.

## Decisión

`IDENTITY_SKIP_CODES=true` omite el código por SMS del cliente, el código del registro y el segundo factor del dueño. La contraseña del dueño y los límites de intentos se mantienen. La invitación de personal, la recuperación de contraseña y la caja siguen pidiendo su código.

Está apagado por defecto. El servicio no arranca si se enciende fuera de `local`.

## Consecuencias

Con el interruptor encendido cualquiera que llegue al entorno local entra con solo un celular. Las pruebas de navegador esperan los códigos, así que necesitan el interruptor apagado. Un negocio registrado sin segundo factor no tendrá su clave de autenticación al volver a encenderlo.
