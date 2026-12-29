# 0022. Títulos con icono

**Estado:** aceptada. Completa la 0020.

## Contexto

Las pantallas eran sobrias, pero costaba distinguir una sección de otra de un vistazo. Se pidió un aspecto más vistoso.

## Decisión

Los títulos de pantalla y de sección usan `Title`, de `packages/ui`, con un icono propio. El color depende del tema y es siempre el mismo: verde para dinero y ubicación, dorado para premios y avisos, violeta para fechas y acuerdos, vino para mensajes y azul para lo demás. Los colores están en `HUES`, en `icons.tsx`.

El icono es decorativo: los lectores de pantalla leen solo el texto. No llevan icono los nombres que escribe el negocio, los montos ni el cartel del QR.

## Consecuencias

Un título nuevo usa `Title`. Un icono nuevo se agrega a `icons.tsx` y toma el azul si no se le asigna otro color.
