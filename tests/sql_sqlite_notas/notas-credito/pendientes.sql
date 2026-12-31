SELECT n.NCC_ID AS pk_cliente,
       n.RUC_EMISOR AS ruc,
       n.AMBIENTE AS ambiente,
       '1' AS tipo_emision,
       '04' AS cod_doc,
       n.ESTAB AS estab,
       n.PTO_EMI AS pto_emi,
       substr('000000000' || n.SECUENCIAL, -9) AS secuencial,
       n.FECHA_EMISION AS fecha_emision,
       '01' AS cod_doc_modificado,
       n.NUM_DOC_MOD AS num_doc_modificado,
       n.FECHA_DOC_MOD AS fecha_emision_doc_sustento,
       n.MOTIVO AS motivo,
       n.TIPO_ID AS tipo_id_comprador,
       n.CLI_ID AS id_comprador,
       n.CLI_RAZON AS razon_social_comprador,
       n.CLI_CORREO AS correo_comprador,
       n.SUBTOTAL AS total_sin_impuestos,
       n.IMPUESTO AS total_impuestos,
       n.TOTAL AS importe_total
FROM nc_cab n
JOIN cab f ON f.FCA_ID = n.FCA_ID_ORIGEN AND f.ESTADO_ELECTRONICO = 'AUTORIZADO'
WHERE n.ESTADO = 'GENERADA' AND n.ESTADO_ELECTRONICO = 'PENDIENTE'
ORDER BY n.NCC_ID
