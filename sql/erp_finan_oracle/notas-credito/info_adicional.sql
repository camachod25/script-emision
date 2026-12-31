SELECT c.NCC_ID          AS pk_cliente,
       'Observacion'     AS nombre,
       c.NCC_OBSERVACION AS valor
FROM ERP_FINAN.FAC_NOTAS_CREDITO_CABECERA c
WHERE c.NCC_ID IN :pks
  AND c.NCC_OBSERVACION IS NOT NULL
