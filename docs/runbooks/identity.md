# Operación de identity

## Claves

- `IDENTITY_FIELD_KEYS`: JSON de versión a clave de 32 bytes en base64. Para rotar, agrega una versión mayor y conserva las anteriores: se cifra con la mayor y se lee con todas.
- `IDENTITY_INDEX_KEY`: clave de los HMAC. **No se puede rotar sin recalcular los índices**; cambiarla impide iniciar sesión a todos.
- `IDENTITY_ACCESS_TOKEN_PRIVATE_KEY`: firma los tokens. Su clave pública se configura en cada servicio.

En producción van en Secret Manager. Perder las claves de campo hace ilegibles los teléfonos, correos y TOTP.

## Sesión comprometida

`audit_log` registra `session.reuse_detected` cuando se reutiliza un token de renovación; la familia ya queda revocada. Para personal, usa `POST /v1/staff/{id}/disable`; para una caja, `POST /v1/devices/{id}/revoke`.

## Cajero bloqueado

Tras 5 PIN incorrectos espera 1 minuto, luego 5, 15 y 60. Un administrador puede generar otra invitación para restablecer el PIN.

## Abuso de SMS

`IDENTITY_OTP_DAILY_CAP` limita los envíos diarios de toda la plataforma. Al alcanzarlo nadie recibe códigos hasta la medianoche UTC. Alerta sugerida: 80% del tope.

## Limpieza

Programa `python -m identity.cleanup` a diario. Borra códigos, sesiones e idempotencia vencidos.
