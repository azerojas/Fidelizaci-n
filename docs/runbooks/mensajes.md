# Códigos por WhatsApp y correo

Todo va en `.env.identity`, que no se sube al repositorio. Después de cambiarlo ejecuta `docker compose up -d backend`.

```
IDENTITY_MESSAGING_PROVIDER=live
IDENTITY_TEST_RECIPIENTS=987654321,tu-correo@gmail.com
IDENTITY_SMTP_USER=
IDENTITY_SMTP_PASSWORD=
IDENTITY_WHATSAPP_TOKEN=
IDENTITY_WHATSAPP_PHONE_NUMBER_ID=
IDENTITY_WHATSAPP_ACCOUNT_ID=
```

En local solo reciben mensajes reales los destinatarios de `IDENTITY_TEST_RECIPIENTS`; los demás van a `docker compose logs backend`. Puedes configurar solo uno de los dos canales.

## Correo con Gmail

1. Activa la verificación en dos pasos de la cuenta que enviará.
2. Crea una contraseña de aplicación en https://myaccount.google.com/apppasswords.
3. Pon el correo en `IDENTITY_SMTP_USER` y la contraseña, sin espacios, en `IDENTITY_SMTP_PASSWORD`.

Otro proveedor: cambia `IDENTITY_SMTP_HOST` y `IDENTITY_SMTP_PORT`. Debe aceptar STARTTLS.

## WhatsApp

1. En https://developers.facebook.com crea una app de tipo negocio y agrega WhatsApp.
2. Copia el token, el identificador del número y el de la cuenta de WhatsApp Business.
3. Si usas el número de prueba de Meta, agrega tu celular como destinatario en esa misma pantalla.
4. Ejecuta `uv run python scripts/dev.py plantilla` y espera a que Meta apruebe la plantilla.

## Si no llega

Busca `whatsapp_failed` o `email_failed` en `docker compose logs backend`. `provider_code` es el código de error de Meta o del servidor de correo.
