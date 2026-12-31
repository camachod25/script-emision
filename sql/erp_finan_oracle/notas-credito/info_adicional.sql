-- La API admite 300 caracteres por valor y la columna 1000.
SELECT c.NCC_ID                          AS pk_cliente,
       'Observacion'                     AS nombre,
       SUBSTR(c.NCC_OBSERVACION, 1, 300) AS valor
FROM ERP_FINAN.FAC_NOTAS_CREDITO_CABECERA c
WHERE c.NCC_ID IN :pks
  AND c.NCC_OBSERVACION IS NOT NULL
