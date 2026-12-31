-- ERROR_ENVIO, vuelta a PENDIENTE o resultado de la API. No pisa la clave ni la fecha de autorización con nulos.
-- Solo toca documentos propios:
--   * si viene clave de acceso, su RUC (pos. 11-23) y su serie + secuencial (pos. 25-39) deben ser los de la nota
--     (la API puede devolver documentos de otro sistema del mismo RUC con el mismo pk_cliente);
--   * la nota debe estar en un estado que maneja el script, o repetir exactamente el mismo resultado (reintento
--     después de un consolidar fallido).
--   * al volver a PENDIENTE desde la consolidación, el reclamo debe ser anterior a :reclamado_antes_de.
-- CAST: un bind NULL sin tipo llega como VARCHAR2 y COALESCE contra una columna DATE daría ORA-00932.
UPDATE ERP_FINAN.FAC_NOTAS_CREDITO_CABECERA
SET NCC_ESTADO_ELECTRONICO   = :estado,
    NCC_MENSAJE_SRI          = :mensaje,
    NCC_CLAVE_ACCESO         = COALESCE(:clave_acceso, NCC_CLAVE_ACCESO),
    NCC_FECHA_AUTORIZACION   = COALESCE(CAST(:fecha_autorizacion AS DATE), NCC_FECHA_AUTORIZACION),
    NCC_FECHA_RESPUESTA      = CASE WHEN :estado IN ('RECIBIDA', 'DEVUELTA', 'AUTORIZADO', 'NO AUTORIZADO')
                                    THEN :fecha_proceso ELSE NCC_FECHA_RESPUESTA END,
    NCC_FECHA_MODIFICACION   = :fecha_proceso,
    NCC_USUARIO_MODIFICACION = 'SCRIPT_EMISION'
WHERE NCC_ID = :pk_cliente
  AND (:reclamado_antes_de IS NULL OR NCC_FECHA_ULTIMO_ENVIO < CAST(:reclamado_antes_de AS DATE))
  AND (:clave_acceso IS NULL
       OR (SUBSTR(:clave_acceso, 11, 13) = NCC_RUC_EMISOR
           AND SUBSTR(:clave_acceso, 25, 15) = NCC_ESTABLECIMIENTO || NCC_CODIGO_PUNTO_EMISION
                                               || LPAD(TO_CHAR(NCC_SECUENCIAL), 9, '0')))
  AND (NCC_ESTADO_ELECTRONICO IN ('EN_PROCESO', 'RECIBIDA', 'DEVUELTA')
       OR (:clave_acceso IS NOT NULL AND NCC_CLAVE_ACCESO = :clave_acceso AND NCC_ESTADO_ELECTRONICO = :estado))
