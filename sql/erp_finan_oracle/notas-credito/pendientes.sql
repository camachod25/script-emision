-- Notas de crédito GENERADA listas para emitir (NCC_ESTADO_ELECTRONICO = 'PENDIENTE').
-- Solo si la factura de origen ya está AUTORIZADO; las demás siguen PENDIENTE hasta una ejecución posterior.
-- NCC_PROPINA no se envía: NCC_TOTAL (= NCC_SUBTOTAL + NCC_IMPUESTO) no la incluye.
-- La API admite 300 caracteres en la dirección y la columna 500.
SELECT c.NCC_ID                                          AS pk_cliente,
       c.NCC_RUC_EMISOR                                  AS ruc,
       c.NCC_AMBIENTE_SRI                                AS ambiente,
       NVL(c.NCC_TIPO_EMISION_SRI, '1')                  AS tipo_emision,
       c.NCC_CODIGO_TIPO_DOCUMENTO                       AS cod_doc,
       c.NCC_ESTABLECIMIENTO                             AS estab,
       c.NCC_CODIGO_PUNTO_EMISION                        AS pto_emi,
       LPAD(TO_CHAR(c.NCC_SECUENCIAL), 9, '0')           AS secuencial,
       TO_CHAR(c.NCC_FECHA_EMISION, 'YYYY-MM-DD')        AS fecha_emision,
       c.NCC_CODIGO_DOC_MODIFICADO                       AS cod_doc_modificado,
       c.NCC_NUMERO_DOC_MODIFICADO                       AS num_doc_modificado,
       TO_CHAR(c.NCC_FECHA_DOC_MODIFICADO, 'YYYY-MM-DD') AS fecha_emision_doc_sustento,
       c.NCC_MOTIVO                                      AS motivo,
       c.NCC_TIPO_IDENTIFICACION_SRI                     AS tipo_id_comprador,
       c.NCC_NUMERO_IDENTIFICACION                       AS id_comprador,
       c.NCC_RAZON_SOCIAL_COMPRADOR                      AS razon_social_comprador,
       SUBSTR(c.NCC_DIRECCION_COMPRADOR, 1, 300)         AS direccion_comprador,
       c.NCC_CORREO_COMPRADOR                            AS correo_comprador,
       c.NCC_MONEDA                                      AS moneda,
       c.NCC_SUBTOTAL                                    AS total_sin_impuestos,
       c.NCC_DESCUENTO                                   AS total_descuento,
       c.NCC_IMPUESTO                                    AS total_impuestos,
       c.NCC_TOTAL                                       AS importe_total
FROM ERP_FINAN.FAC_NOTAS_CREDITO_CABECERA c
JOIN ERP_FINAN.FAC_FACTURAS_CABECERA f ON f.FCA_ID = c.FCA_ID_ORIGEN
WHERE c.NCC_ESTADO = 'GENERADA'
  AND c.NCC_ESTADO_ELECTRONICO = 'PENDIENTE'
  AND f.FCA_ESTADO_ELECTRONICO = 'AUTORIZADO'
ORDER BY c.NCC_ID
