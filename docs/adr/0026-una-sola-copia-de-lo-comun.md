# 0026. Una sola copia de lo común

**Estado:** aceptada

## Decisión

Lo que usan varios servicios vive en `packages/service-kit`: arranque, sesiones de base de datos, idempotencia, textos y fechas válidos, IP del cliente, limpieza y migraciones. Lo que usan las dos aplicaciones web vive en `packages/ui`. Las pruebas comparten `tests/support`.

`domain` y `application` siguen sin importar `service_kit`. Por eso algunos puertos y constantes se repiten entre servicios a propósito: cada servicio puede cambiar sin arrastrar a los demás.

Los textos, montos y fechas de entrada usan los tipos de `service_kit.schemas`, que rechazan caracteres de control y valores fuera de rango antes de llegar a la base de datos.

## Consecuencias

Un cambio en `service_kit` afecta a los cinco servicios y exige ejecutar todas las pruebas. Los identificadores de local en citas, pagos, reseñas y zonas no se comprueban contra identity; cada negocio solo puede afectar a sus propios datos.
