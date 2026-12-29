# 0023. Portada, ventanas y campos

**Estado:** aceptada. Completa la 0020 y la 0022.

## Contexto

Las pantallas se veían simples y mezclaban listas con formularios abiertos. Los campos no mostraban su unidad ni permitían revisar la contraseña escrita.

## Decisión

Cada pantalla con sesión abre con `Cover`: franja azul oscuro con el título, una explicación corta, la acción principal y las pestañas.

Crear o cambiar algo se hace en una ventana, con `Adder` o `Sheet`, sin salir de la lista. En celular la ventana sube desde abajo. Se monta en `document.body` para no heredar los estilos de la tabla que la abre. El primer campo recibe el foco y la tecla Escape la cierra.

`Field` muestra el icono según el tipo de dato, la unidad (`S/`, `%`) fuera del texto que se escribe, botones para subir y bajar en los números y un botón para ver la contraseña.

La lista de clientes se busca por nombre o código y crece de 12 en 12.

## Consecuencias

Una pantalla nueva usa `Cover` y no deja formularios de alta abiertos. Las ventanas usan `<dialog>` nativo, compatible con la política de contenido estricta. `packages/ui` declara `react-dom` como dependencia de la aplicación que lo usa.
