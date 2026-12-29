# 0028. El cliente solo ve sus tarjetas

**Estado:** aceptada

## Contexto

La app del cliente tenía cuatro pestañas: Tarjetas, Citas, Avisos y Cuenta. El cliente solo quiere ver sus sellos, y se registra con su celular sin sentir que abre una cuenta.

## Decisión

La app abre en una sola tarjeta y no tiene menú. Quien tiene varias cambia con «Cambiar de tarjeta». Tampoco muestra ahí la próxima cita ni las promociones.

Al pie queda un enlace a «Privacidad y ajustes», con los permisos, el cierre de sesión y el borrado de datos. No se quita porque el cliente debe poder retirar su permiso y borrar sus datos.

`/citas` y `/avisos` siguen funcionando con su dirección, pero ningún enlace lleva a ellas.

## Consecuencias

Un cliente nuevo no descubre las citas ni activa los avisos en su celular. Si el negocio las necesita, debe compartir la dirección. Reemplaza lo dicho sobre las pestañas del cliente en 0018.
