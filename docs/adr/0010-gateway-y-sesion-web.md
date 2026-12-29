# 0010. Gateway y sesión web

**Estado:** aceptada

**Decisión.**

- El gateway solo reenvía rutas de una lista explícita por aplicación. Una prueba comprueba que cada una exista en los contratos y que `/internal` no sea alcanzable.
- Los tokens viajan en cookies `__Host-`, `HttpOnly`, `Secure` y `SameSite=Lax`, distintas para cliente y negocio. El navegador nunca los recibe en el cuerpo.
- Toda escritura exige un `Origin` conocido y la cabecera `X-Requested-With`.
- La renovación es explícita y se serializa entre pestañas con Web Locks; el gateway no renueva por su cuenta para no disparar la detección de reuso.
- En Cloud Run, el token de servicio va en `X-Serverless-Authorization` y el del usuario sigue en `Authorization`.
- Las web usan CSP con nonce por petición, sin `unsafe-inline`.

**Consecuencias.** Agregar una ruta exige tocar la lista del gateway. Las páginas no se pueden servir como archivos estáticos.
