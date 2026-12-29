# 0027. Códigos por WhatsApp y correo

**Estado:** aceptada

## Contexto

Los códigos solo salían por consola, así que no se podía probar con un teléfono real.

## Decisión

El código del cliente llega por la API de WhatsApp de Meta, con una plantilla de autenticación. Los correos salen por SMTP. Ambos son adaptadores de `MessageSender`.

En local solo reciben mensajes reales los destinatarios de `IDENTITY_TEST_RECIPIENTS`. Las herramientas de demostración y las pruebas usan celulares al azar, que pueden ser de otras personas.

Para el teléfono, `dev.py telefono` abre túneles temporales de Cloudflare: la sesión y la cámara exigen HTTPS. El comando activa los códigos antes de abrirlos.

## Consecuencias

Si el envío falla, la persona ve un aviso y puede reintentar. Al recuperar la contraseña el fallo solo queda en el registro, para no revelar si el correo existe.

Fuera de local, `identity` no arranca sin los dos canales. Terraform todavía no declara sus variables ni secretos.
