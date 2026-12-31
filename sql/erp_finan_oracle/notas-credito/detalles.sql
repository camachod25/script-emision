-- Una fila por línea; cada línea tiene un solo impuesto en este ERP.
SELECT d.NCC_ID                AS pk_cliente,
       d.NCD_LINEA             AS linea,
       d.NCD_CODIGO_PRODUCTO   AS codigo_principal,
       d.NCD_NOMBRE_PRODUCTO   AS descripcion,
       d.NCD_CANTIDAD          AS cantidad,
       d.NCD_PRECIO_UNITARIO   AS precio_unitario,
       d.NCD_DESCUENTO         AS descuento,
       d.NCD_SUBTOTAL          AS precio_total_sin_impuestos,
       d.NCD_CODIGO_IMPUESTO   AS impuesto_codigo,
       d.NCD_CODIGO_PORCENTAJE AS impuesto_codigo_porcentaje,
       d.NCD_TARIFA            AS impuesto_tarifa,
       d.NCD_SUBTOTAL          AS impuesto_base_imponible,
       d.NCD_IMPUESTO          AS impuesto_valor
FROM ERP_FINAN.FAC_NOTAS_CREDITO_DETALLE d
WHERE d.NCC_ID IN :pks
ORDER BY d.NCC_ID, d.NCD_LINEA
