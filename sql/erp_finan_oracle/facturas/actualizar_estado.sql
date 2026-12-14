-- ERROR_ENVIO, vuelta a PENDIENTE o resultado de la API. No pisa la clave ni la fecha de autorización con nulos.
-- Solo toca documentos propios:
--   * si viene clave de acceso, su RUC (pos. 11-23) y su serie + secuencial (pos. 25-39) deben ser los de la factura
--     (la API puede devolver documentos de otro sistema del mismo RUC con el mismo pk_cliente);
--   * la factura debe estar en un estado que maneja el script, o repetir exactamente el mismo resultado (reintento
--     después de un consolidar fallido).
--   * al volver a PENDIENTE desde la consolidación, el reclamo debe ser anterior a :reclamado_antes_de.
-- CAST: un bind NULL sin tipo llega como VARCHAR2 y COALESCE contra una columna DATE daría ORA-00932.
UPDATE ERP_FINAN.FAC_FACTURAS_CABECERA
SET FCA_ESTADO_ELECTRONICO   = :estado,
    FCA_MENSAJE_SRI          = :mensaje,
    FCA_CLAVE_ACCESO         = COALESCE(:clave_acceso, FCA_CLAVE_ACCESO),
    FCA_FECHA_AUTORIZACION   = COALESCE(CAST(:fecha_autorizacion AS DATE), FCA_FECHA_AUTORIZACION),
    FCA_FECHA_RESPUESTA      = CASE WHEN :estado IN ('RECIBIDA', 'DEVUELTA', 'AUTORIZADO', 'NO AUTORIZADO')
                                    THEN :fecha_proceso ELSE FCA_FECHA_RESPUESTA END,
    FCA_FECHA_MODIFICACION   = :fecha_proceso,
    FCA_USUARIO_MODIFICACION = 'SCRIPT_EMISION'
WHERE FCA_ID = :pk_cliente
  AND (:reclamado_antes_de IS NULL OR FCA_FECHA_ULTIMO_ENVIO < CAST(:reclamado_antes_de AS DATE))
  AND (:clave_acceso IS NULL
       OR (SUBSTR(:clave_acceso, 11, 13) = PAR_VALOR_TEXTO_RUC_EMISOR
           AND SUBSTR(:clave_acceso, 25, 15) = PAR_ESTABLECIMIENTO || UDC_CODIGO_PUNTO_EMISION
                                               || LPAD(TO_CHAR(FCA_SECUENCIAL), 9, '0')))
  AND (FCA_ESTADO_ELECTRONICO IN ('EN_PROCESO', 'RECIBIDA', 'DEVUELTA')
       OR (:clave_acceso IS NOT NULL AND FCA_CLAVE_ACCESO = :clave_acceso AND FCA_ESTADO_ELECTRONICO = :estado))
