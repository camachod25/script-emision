SELECT NCC_ID AS pk_cliente, LINEA AS linea, CODIGO AS codigo_principal, NOMBRE AS descripcion,
       CANTIDAD AS cantidad, PRECIO AS precio_unitario, DESCUENTO AS descuento,
       SUBTOTAL AS precio_total_sin_impuestos,
       COD_IMP AS impuesto_codigo, COD_PORC AS impuesto_codigo_porcentaje, TARIFA AS impuesto_tarifa,
       SUBTOTAL AS impuesto_base_imponible, IMPUESTO AS impuesto_valor
FROM nc_det
WHERE NCC_ID IN :pks
ORDER BY NCC_ID, LINEA
