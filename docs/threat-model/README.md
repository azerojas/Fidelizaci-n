# Modelo de amenazas

| Amenaza | Control | Prueba o evidencia |
|---|---|---|
| Un negocio lee datos de otro | Autorización, `tenant_id` y RLS forzada | `test_security.py` y `assert_rls` en cada servicio |
| Cajero se regala sellos | Celular vinculado, límite diario, motivo y auditoría | `self_assignment` en `loyalty` y `payments` |
| Avisar un pago falso, en efectivo o con billetera | La caja comprueba el dinero y aprueba, vence a los 10 minutos, uno por cliente y local; un aviso automático posterior no da otro sello | `test_payments.py` |
| Reuso o copia de un QR | Vigencia corta y uso único | `test_flows.py`, prueba de punta a punta |
| Pago falso por webhook | HMAC o reconsulta; URL revocable | Pruebas de `payments` |
| Celular de cobro robado | Clave en Keystore, revocación desde el panel | Pruebas de `payments`; falta Play Integrity |
| App falsa que imita a Yape | Paquete permitido y certificado de firma | Solo revisión de código |
| Robo de sesión por XSS | Cookies `HttpOnly`, CSP con nonce | Prueba de punta a punta sin violaciones |
| CSRF | `SameSite`, `Origin` y cabecera propia | `test_gateway.py` |
| Acceso directo a `/internal` | Lista del gateway, tráfico interno e IAM | `test_gateway.py`; IAM sin probar en la nube |
| Gasto por SMS | Turnstile, límites y tope diario | Pruebas de `identity` |
| Saturar el servicio | Tope por proceso con 503, límites por ruta y por IP, máximo de instancias | `test_overload.py`, `test_gateway.py`; el borde, sin probar en la nube |
| Fuga de la base | Teléfonos cifrados y HMAC con clave externa | Pruebas de `identity` |
| Imagen maliciosa como logo | Se decodifica y se crea de nuevo en WebP; sin SVG; `nosniff` | `test_flows.py` de `loyalty` |
| Seguir a un cliente por su ubicación | Permiso aparte, solo distancia redondeada, 15 minutos, conteos sin nombres | `test_nearby.py` |
| Deuda sin control en la red | Límite por acuerdo y asientos que suman cero | `test_network.py` |

## Riesgos abiertos

- Cloud KMS para cifrado de sobre no está integrado: las claves de datos están en Secret Manager.
- La auditoría no se copia todavía a almacenamiento con retención bloqueada.
- La administración interna de la plataforma no existe; no debe hacerse con acceso directo a la base.
- La exportación de datos del dueño (`POST /exports`) no está construida.
- Al recuperar la contraseña, la respuesta tarda más si el correo existe, porque espera el envío.
- Falta una prueba de intrusión externa.
- El cliente puede falsear su ubicación para recibir una oferta cercana; el daño se limita a un aviso.
- Quien conozca el correo de un dueño puede impedirle entrar 15 minutos con 5 intentos fallidos.
