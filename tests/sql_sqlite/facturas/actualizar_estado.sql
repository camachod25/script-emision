UPDATE cab
SET ESTADO_ELECTRONICO = :estado,
    MENSAJE = :mensaje,
    CLAVE_ACCESO = COALESCE(:clave_acceso, CLAVE_ACCESO),
    FECHA_AUTORIZACION = COALESCE(:fecha_autorizacion, FECHA_AUTORIZACION),
    FECHA_RESPUESTA = :fecha_proceso
WHERE FCA_ID = :pk_cliente
