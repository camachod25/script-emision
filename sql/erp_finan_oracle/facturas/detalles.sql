-- Una fila por línea; cada línea tiene un solo impuesto en este ERP.
SELECT d.FCA_ID                AS pk_cliente,
       d.FDE_LINEA             AS linea,
       d.PRD_CODIGO            AS codigo_principal,
       d.PRD_NOMBRE            AS descripcion,
       d.FDE_CANTIDAD          AS cantidad,
       d.FDE_PRECIO_UNITARIO   AS precio_unitario,
       d.FDE_DESCUENTO         AS descuento,
       d.FDE_SUBTOTAL          AS precio_total_sin_impuestos,
       d.FDE_CODIGO_IMPUESTO   AS impuesto_codigo,
       d.FDE_CODIGO_PORCENTAJE AS impuesto_codigo_porcentaje,
       d.FDE_TARIFA            AS impuesto_tarifa,
       d.FDE_SUBTOTAL          AS impuesto_base_imponible,
       d.FDE_IMPUESTO          AS impuesto_valor
FROM ERP_FINAN.FAC_FACTURAS_DETALLE d
WHERE d.FCA_ID IN :pks
ORDER BY d.FCA_ID, d.FDE_LINEA
