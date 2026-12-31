UPDATE nc_cab
SET ESTADO_ELECTRONICO = :estado,
    MENSAJE = :mensaje,
    CLAVE_ACCESO = COALESCE(:clave_acceso, CLAVE_ACCESO),
    FECHA_AUTORIZACION = COALESCE(:fecha_autorizacion, FECHA_AUTORIZACION),
    FECHA_RESPUESTA = :fecha_proceso
WHERE NCC_ID = :pk_cliente
  AND (:reclamado_antes_de IS NULL OR FECHA_ULTIMO_ENVIO < :reclamado_antes_de)
  AND (:clave_acceso IS NULL
       OR (substr(:clave_acceso, 11, 13) = RUC_EMISOR
           AND substr(:clave_acceso, 25, 15) = ESTAB || PTO_EMI || substr('000000000' || SECUENCIAL, -9)))
  AND (ESTADO_ELECTRONICO IN ('EN_PROCESO', 'RECIBIDA', 'DEVUELTA')
       OR (:clave_acceso IS NOT NULL AND CLAVE_ACCESO = :clave_acceso AND ESTADO_ELECTRONICO = :estado))
