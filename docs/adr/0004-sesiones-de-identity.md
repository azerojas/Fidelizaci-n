# 0004. Sesiones de identity

**Estado:** aceptada

**Contexto.** Hay personal de negocios, cajeros en dispositivos compartidos y clientes con teléfono. `gateway-bff` es dueño de la sesión web.

**Decisión.**

- `identity` devuelve los tokens en el cuerpo. `gateway-bff` los guardará en cookies `HttpOnly` y aplicará CSRF; no deben llegar a JavaScript.
- El token de acceso EdDSA dura 10 minutos. El de renovación rota en cada uso y su reutilización revoca la familia. La familia vence a las 12 horas para personal y a los 90 días para clientes, sin extenderse.
- El dueño y el administrador usan contraseña y TOTP. El cajero usa un dispositivo autorizado de su sucursal, un código de usuario y un PIN.
- El teléfono del cajero se guarda solo como HMAC. Si coincide con un cliente, el token incluye `linked_customer_id` y `loyalty` impide que opere su propia tarjeta.

**Consecuencias.** Deshabilitar a una persona o dispositivo corta la renovación al instante, pero un token ya emitido vale hasta 10 minutos. `gateway-bff` debe serializar las renovaciones de una misma sesión para no provocar una revocación.
