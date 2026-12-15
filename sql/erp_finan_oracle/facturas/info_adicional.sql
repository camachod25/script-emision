SELECT c.FCA_ID          AS pk_cliente,
       'Observacion'     AS nombre,
       c.FCA_OBSERVACION AS valor
FROM ERP_FINAN.FAC_FACTURAS_CABECERA c
WHERE c.FCA_ID IN :pks
  AND c.FCA_OBSERVACION IS NOT NULL
