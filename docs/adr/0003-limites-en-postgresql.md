# 0003. Límites por ruta en PostgreSQL

**Estado:** aceptada, revisar con mediciones

**Contexto.** Un contador en memoria no se comparte entre instancias de Cloud Run y Redis añade un costo fijo.

**Decisión.** Una ventana fija por ruta y actor en la tabla `rate_limit`, confirmada en su propia transacción para contar también las solicitudes fallidas.

**Consecuencias.** Una escritura pequeña por solicitud autenticada. Cloudflare sigue siendo la primera defensa. Una ventana fija admite hasta el doble del límite en su borde.
