# 0031. QR y NFC para opinar en Google

**Estado:** aceptada. Amplía 0021.

## Contexto

El botón «Puntúanos» solo lo ve quien recibe un sello. Se pidió un cartel con QR y una tarjeta NFC que lleven directo a opinar.

## Decisión

- El QR y la tarjeta NFC contienen el enlace de Google del local, sin pasar por nuestro servidor. Funcionan aunque la plataforma esté apagada.
- El panel tiene un apartado propio, «Opiniones», con el cartel, la tarjeta NFC y el enlace.
- El enlace guardado abre siempre el cuadro para opinar, nunca la ficha del mapa. `directReviewUrl` completa los de `g.page` y convierte la dirección larga de Google Maps en la de opinar, con el identificador del lugar que contiene. Los enlaces cortos de Maps se rechazan porque no lo llevan.
- La tarjeta se graba desde Chrome en Android con Web NFC, que exige HTTPS. En otros equipos se copia el enlace.
- Después de grabarla se puede bloquear. Sin bloqueo, cualquiera con un celular puede cambiar su destino.
- Opinar no da sellos ni premios, y se pide a todos por igual.

## Consecuencias

Google no documenta cómo se forma el identificador del lugar. Si lo cambia, la conversión de direcciones largas deja de servir, pero los enlaces de «Pedir reseñas» siguen funcionando.

No sabemos cuántos escanean ni si opinan. Si cambia el enlace de Google, hay que imprimir otro cartel y grabar otra vez la tarjeta; una bloqueada se reemplaza.
