# 0014. Sistema visual

**Estado:** aceptada. La 0015 cambia los colores, las letras y el tema por defecto.

## Contexto

La guía de diseño define el aspecto, los textos y los estados de las dos aplicaciones. También propone Tailwind, Radix, TanStack Query, React Hook Form, Serwist y Storybook.

## Decisión

Se adoptan sus variables, letras, colores, iconos por rubro, componentes, textos, tema oscuro y letra grande. Se mantiene el código actual: CSS propio sobre variables, `dialog` nativo y los ganchos de `packages/ui`. Cambiar esas bibliotecas reescribiría flujos ya probados sin mejorar lo que ve la persona.

El color de cada tarjeta sale del identificador del negocio, entre los cinco colores aprobados. El rubro llega en `GET /me` y `GET /public/branches/{code}`.

El tema y la letra grande se guardan en cookies sin datos personales, para que la página cargue ya con el aspecto elegido. El último negocio usado se guarda en el dispositivo y se borra al cerrar sesión.

## Consecuencias

Quedan pendientes porque necesitan cambios en los servicios: deshacer un sello en caja durante 8 segundos, sellar sin internet y mostrar las horas ocupadas. También falta probar con personas y con lectores de pantalla.

El recorrido de Playwright revisa con axe cada pantalla capturada en ambos temas; las del cliente y la caja, a 360 px.
