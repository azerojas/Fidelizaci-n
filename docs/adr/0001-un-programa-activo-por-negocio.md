# 0001. Un programa activo por negocio

**Estado:** aceptada

**Contexto.** Un pago genera como máximo un movimiento de fidelización. Con varios programas activos habría que elegir uno de forma arbitraria o romper ese invariante.

**Decisión.** Cada negocio tiene como máximo un programa `ACTIVE`, garantizado por un índice único parcial. El tipo de un programa no cambia; para usar otro se pausa el actual y se crea uno nuevo.

**Consecuencias.** La asignación es predecible. Las cuentas de un programa pausado conservan su saldo y se pueden canjear. Varios programas simultáneos exigirían una regla de selección explícita.
