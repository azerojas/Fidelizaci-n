# 0020. Estilo sobrio y controles propios

**Estado:** aceptada. Reemplaza la parte visual de 0015.

Se pidió un aspecto más profesional, minimalista y con toques de formalidad, y que el panel deje de parecer pensado para un celular.

- **Color:** azul tinta para acciones y menú, papel gris frío de fondo y granate en los sellos. El tema claro es el inicial; el oscuro sigue disponible. Los valores están al inicio de `packages/ui/src/styles.css`.
- **Letra:** Source Serif 4 en los títulos y Public Sans en el resto. Reemplazan a Oxanium y Atkinson Hyperlegible.
- **Tarjeta:** conserva formas, colores y acabados guardados, con tonos sobrios y nombres nuevos. No cambian los valores de la base de datos. Se quitaron el brillo y la inclinación con el mouse.
- **Controles:** la lista (`Select`), el calendario (`DateField`), la hora (`TimeField`) y las flechas de los números son propios, porque los del navegador no se pueden diseñar igual en todos los equipos. Funcionan con teclado y lector de pantalla.
- **Tablas:** `DataTable` muestra tablas en computadora y bloques en el celular.
