# 0015. Cada negocio elige su tarjeta, con aspecto futurista

**Estado:** aceptada. Reemplaza los colores, las letras y el tema por defecto de la decisión 0014.

## Contexto

La 0014 asignaba el color de la tarjeta según el identificador del negocio. Se pidió que cada negocio elija la forma de su tarjeta y que todo el diseño sea lo más futurista posible.

## Decisión

El programa guarda tres datos: forma (`chip`, `ticket`, `capsule`, `leaf`, `postal`), color (`magenta`, `cyan`, `lime`, `orange`, `violet`, `graphite`) y acabado (`holo`, `grid`, `waves`, `plain`). Son listas cerradas, comprobadas en la API y en la base. No se acepta CSS, imágenes ni colores libres: así ninguna tarjeta queda ilegible ni sirve para inyectar contenido.

`design` es opcional al crear y al actualizar. Al crear, vale chip, magenta y holograma; al actualizar, se conserva el que había. Los sellos toman la forma de la tarjeta.

El aspecto parte de los afiches chicha: colores flúor sobre noche violeta y sellos que se encienden como celdas. Los títulos usan Oxanium y el texto sigue en Atkinson Hyperlegible. El tema oscuro es el inicial en las dos aplicaciones; claro y automático se pueden elegir.

El reflejo sigue al ratón o a la inclinación del celular, y se apaga con «reducir movimiento». Las esquinas cortadas usan `corner-shape`; donde no existe, quedan redondeadas.

## Consecuencias

Axe no mide el contraste sobre degradados, así que `packages/ui/src/contrast.test.ts` lo calcula para cada color con cada acabado. Un color o acabado nuevo necesita una migración, un estilo y pasar esa prueba.

Los programas existentes quedaron con el diseño por defecto. La tarjeta de un cliente cambia en cuanto su negocio publica otro diseño.
