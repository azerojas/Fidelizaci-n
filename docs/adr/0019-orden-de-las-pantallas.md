# 0019. Orden de las pantallas

**Estado:** aceptada

Los formularios para crear o configurar estaban siempre abiertos y mezclados con el trabajo diario. En un celular, «Mi tarjeta» medía más de tres pantallas de alto.

Cada pantalla sigue ahora la misma regla: primero el trabajo, crear solo cuando se pide y la configuración aparte.

- Lo que ya existe se muestra primero. El formulario para agregar se abre con un botón y se cierra al guardar. Si la lista está vacía, puede empezar abierto.
- La configuración que se toca pocas veces va en su propia parte: «Servicios y horarios» en Citas y «Enviadas y programadas» en Promociones.
- «Mi tarjeta» muestra una parte del diseño a la vez, con la tarjeta siempre a la vista.
- En el celular, el panel tiene abajo un acceso a Inicio, Pagos, Citas y Clientes. El resto sigue en el menú.
- Las tablas se convierten en bloques en el celular, sin desplazamiento lateral.

Las piezas comunes son `Adder` y `Tabs`, en `packages/ui`.
