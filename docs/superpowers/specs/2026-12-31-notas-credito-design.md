# Notas de crédito en script-emision — diseño

Estado: aprobado (2026-12-31). Complementa `2026-12-14-script-emision-design.md`.

## Intención
Emitir y consolidar las notas de crédito del ERP (`FAC_NOTAS_CREDITO_CABECERA` / `_DETALLE`) con el mismo flujo,
estados y protecciones que las facturas.

## Objetivos y límites
- Objetivo: `procesar`, `emitir`, `consolidar` y `validar-sql` funcionan con `notas-credito`.
- Fuera de alcance: notas de débito y los demás tipos; cambios en la API; cambios en las tablas del ERP.
- No debe pasar: que cambie el comportamiento de las facturas, ni que se inventen pagos.

## Enfoques
1. **Diferencias declaradas por tipo en `TIPOS` (elegido).** Cada tipo indica sus campos extra de cabecera y si lleva
   pagos; contrato, ensamblado y cuadre lo consultan. `validar-sql` detecta lo que falte y sirve para otros tipos.
2. Solo SQL con un `pagos.sql` ficticio: menos código, pero inventa pagos y el contrato no exige los campos nuevos.
3. Caso de uso aparte: descartado, duplica el flujo.

## Diseño
- Campos obligatorios de cabecera en `notas-credito`: `cod_doc_modificado`, `num_doc_modificado`,
  `fecha_emision_doc_sustento`, `motivo`. En los demás tipos no forman parte del contrato.
- `notas-credito` no lleva pagos: `pagos.sql` no se exige ni se lee, el cuadre no los pide y el payload omite `pagos`.
- Perfil `sql/erp_finan_oracle/notas-credito/`: `pendientes`, `detalles`, `info_adicional`, `reclamar`,
  `actualizar_estado`, `rucs_en_curso`, sobre columnas `NCC_*` / `NCD_*`, con las mismas condiciones que facturas.
- `propina` no se selecciona: `NCC_TOTAL = NCC_SUBTOTAL + NCC_IMPUESTO` y `valorModificacion` de la API la excluyen.
- `direccion_comprador` se recorta a 300 caracteres (el ERP admite 500; la API, 300).
- La observación también se recorta a 300 (el ERP admite 1000). Tras la revisión, el mismo recorte de dirección y
  observación se aplicó al perfil de facturas.
- Factura de origen: `pendientes` solo devuelve notas cuya factura (`FCA_ID_ORIGEN`) tiene
  `FCA_ESTADO_ELECTRONICO = 'AUTORIZADO'`. Las demás siguen `PENDIENTE` hasta una ejecución posterior.
  Consecuencia aceptada: si la factura nunca figura `AUTORIZADO` en el ERP, su nota no sale.

## Supuesto por confirmar en el ERP
Las notas listas quedan con `NCC_ESTADO = 'GENERADA'` y `NCC_ESTADO_ELECTRONICO = 'PENDIENTE'`.

## Verificación
Pruebas en SQLite del flujo completo de una nota, del contrato por tipo y del perfil Oracle (texto de los `.sql`).
Contra Oracle: `validar-sql` prueba las consultas; los `UPDATE` se comprueban emitiendo una nota en ambiente de pruebas.
