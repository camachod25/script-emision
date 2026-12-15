-- Facturas GENERADA listas para emitir (FCA_ESTADO_ELECTRONICO = 'PENDIENTE').
SELECT c.FCA_ID                                   AS pk_cliente,
       c.PAR_VALOR_TEXTO_RUC_EMISOR               AS ruc,
       c.FCA_AMBIENTE_SRI                         AS ambiente,
       NVL(c.FCA_TIPO_EMISION_SRI, '1')           AS tipo_emision,
       c.UDC_CODIGO_TIPO_DOCUMENTO                AS cod_doc,
       c.PAR_ESTABLECIMIENTO                      AS estab,
       c.UDC_CODIGO_PUNTO_EMISION                 AS pto_emi,
       LPAD(TO_CHAR(c.FCA_SECUENCIAL), 9, '0')    AS secuencial,
       TO_CHAR(c.FCA_FECHA_EMISION, 'YYYY-MM-DD') AS fecha_emision,
       c.FCA_TIPO_IDENTIFICACION_SRI              AS tipo_id_comprador,
       c.CLI_NUMERO_IDENTIFICACION                AS id_comprador,
       c.CLI_RAZON_SOCIAL                         AS razon_social_comprador,
       c.CLI_DIRECCION                            AS direccion_comprador,
       c.CLI_CORREO                               AS correo_comprador,
       c.FCA_PROPINA                              AS propina,
       c.FCA_MONEDA                               AS moneda,
       c.FCA_SUBTOTAL                             AS total_sin_impuestos,
       c.FCA_DESCUENTO                            AS total_descuento,
       c.FCA_IMPUESTO                             AS total_impuestos,
       c.FCA_TOTAL                                AS importe_total
FROM ERP_FINAN.FAC_FACTURAS_CABECERA c
WHERE c.FCA_ESTADO = 'GENERADA'
  AND c.FCA_ESTADO_ELECTRONICO = 'PENDIENTE'
ORDER BY c.FCA_ID
