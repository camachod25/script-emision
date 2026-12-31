SELECT NCC_ID AS pk_cliente, 'Observacion' AS nombre, OBSERVACION AS valor
FROM nc_cab WHERE NCC_ID IN :pks AND OBSERVACION IS NOT NULL
