# 0006. Token firmado de sucursal

**Estado:** aceptada

**Contexto.** El cliente no pertenece a un negocio en su sesión. `payments` y `booking` necesitan saber en qué sucursal opera sin consultar la base de `identity` ni confiar en un identificador enviado por el navegador.

**Decisión.** `identity` firma un token de sucursal de una hora con audiencia `fidelizacion-branch`. Lo entrega al leer el QR público o al listar las sucursales de un negocio donde el cliente ya está registrado. Los demás servicios verifican la firma con la misma clave pública de los accesos.

**Consecuencias.** Rotar el código de una sucursal deja válido el token ya emitido hasta una hora. El token no da acceso a datos: solo indica el lugar.
