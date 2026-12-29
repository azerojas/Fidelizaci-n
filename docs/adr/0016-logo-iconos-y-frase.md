# 0016. Logo, iconos y frase en la tarjeta

**Estado:** aceptada. Amplía la decisión 0015.

## Contexto

Se pidió que cada negocio suba su logo y que la tarjeta se pueda personalizar más. La 0015 no aceptaba imágenes porque un archivo ajeno puede traer contenido activo o romper el diseño.

## Decisión

El programa guarda también un icono de una lista cerrada (`rubro`, `logo` y 25 dibujos propios) y una frase de hasta 40 letras.

El logo es del negocio y hay uno solo. El navegador lo reduce a 256 píxeles y `loyalty` lo vuelve a crear con Pillow: acepta PNG, JPEG y WebP de hasta 2048 píxeles por lado y guarda siempre un WebP nuevo de 256 × 256. SVG queda fuera porque puede contener código. El archivo original no se guarda.

Se guarda en PostgreSQL, en `card_logo`, con seguridad por filas. Pesa menos de 200 KB y hay uno por negocio, así que no compensa agregar un almacén de archivos. Cada cambio crea un identificador nuevo; por eso `GET /public/logos/{id}` es pública y se puede guardar en caché sin límite.

En la tarjeta va sobre fondo blanco para que se lea con cualquier color.

## Consecuencias

`/v1/public/logos/{logo_id}` es la única ruta de `loyalty` sin sesión; una prueba lo vigila. Un icono nuevo necesita una migración, el dibujo y su nombre en `packages/ui`. Nadie revisa las imágenes: un negocio puede subir un logo ajeno, así que los términos de uso deben prohibirlo.
