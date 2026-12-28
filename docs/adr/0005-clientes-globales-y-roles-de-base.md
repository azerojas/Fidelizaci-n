# 0005. Clientes globales y roles de base de datos

**Estado:** aceptada

**Contexto.** Un cliente usa varios negocios, y al iniciar sesión todavía no se conoce el negocio. Una sola política de RLS por `tenant_id` no cubre esos casos.

**Decisión.**

- `customer` es global. `tenant_customer` registra su relación con cada negocio, y los eventos se emiten por negocio.
- `identity_app` solo ve su negocio y no puede leer contraseñas, PIN, TOTP ni clientes. `identity_customer` solo ve su propia cuenta. `identity_auth` atiende los flujos previos a la sesión con permisos limitados por tabla y columna.
- El consentimiento es de solo inserción. El de servicio es general; el de marketing es por negocio y se publica en `consent.changed`.
- Al eliminar la cuenta se borra el teléfono y su HMAC. Las relaciones y consentimientos quedan con un identificador opaco.

**Consecuencias.** Un error en los flujos de `identity_auth` tiene más alcance que en los demás; sus rutas requieren revisión cuidadosa. Crear un administrador con un correo ya usado responde 409, lo que revela su existencia a un dueño autenticado.
