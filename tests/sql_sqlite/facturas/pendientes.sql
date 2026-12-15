SELECT FCA_ID AS pk_cliente,
       RUC_EMISOR AS ruc,
       AMBIENTE AS ambiente,
       '1' AS tipo_emision,
       '01' AS cod_doc,
       ESTAB AS estab,
       PTO_EMI AS pto_emi,
       substr('000000000' || SECUENCIAL, -9) AS secuencial,
       FECHA_EMISION AS fecha_emision,
       TIPO_ID AS tipo_id_comprador,
       CLI_ID AS id_comprador,
       CLI_RAZON AS razon_social_comprador,
       CLI_CORREO AS correo_comprador,
       SUBTOTAL AS total_sin_impuestos,
       IMPUESTO AS total_impuestos,
       TOTAL AS importe_total
FROM cab
WHERE ESTADO = 'GENERADA' AND ESTADO_ELECTRONICO = 'PENDIENTE'
ORDER BY FCA_ID
