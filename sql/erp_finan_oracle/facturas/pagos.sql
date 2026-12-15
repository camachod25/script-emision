-- Un solo pago por factura, tomado de la cabecera.
SELECT c.FCA_ID         AS pk_cliente,
       c.FCA_FORMA_PAGO AS forma_pago,
       c.FCA_TOTAL      AS total
FROM ERP_FINAN.FAC_FACTURAS_CABECERA c
WHERE c.FCA_ID IN :pks
