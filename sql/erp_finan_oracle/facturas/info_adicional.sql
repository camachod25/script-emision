-- La API admite 300 caracteres por valor.
SELECT c.FCA_ID                          AS pk_cliente,
       'Observacion'                     AS nombre,
       SUBSTR(c.FCA_OBSERVACION, 1, 300) AS valor
FROM ERP_FINAN.FAC_FACTURAS_CABECERA c
WHERE c.FCA_ID IN :pks
  AND c.FCA_OBSERVACION IS NOT NULL
