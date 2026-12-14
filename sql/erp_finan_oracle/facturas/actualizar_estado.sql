-- ERROR_ENVIO, vuelta a PENDIENTE o resultado de la API. No pisa la clave ni la fecha de autorización con nulos.
UPDATE ERP_FINAN.FAC_FACTURAS_CABECERA
SET FCA_ESTADO_ELECTRONICO   = :estado,
    FCA_MENSAJE_SRI          = :mensaje,
    FCA_CLAVE_ACCESO         = COALESCE(:clave_acceso, FCA_CLAVE_ACCESO),
    FCA_FECHA_AUTORIZACION   = COALESCE(:fecha_autorizacion, FCA_FECHA_AUTORIZACION),
    FCA_FECHA_RESPUESTA      = CASE WHEN :estado IN ('RECIBIDA', 'DEVUELTA', 'AUTORIZADO', 'NO AUTORIZADO')
                                    THEN :fecha_proceso ELSE FCA_FECHA_RESPUESTA END,
    FCA_FECHA_MODIFICACION   = :fecha_proceso,
    FCA_USUARIO_MODIFICACION = 'SCRIPT_EMISION'
WHERE FCA_ID = :pk_cliente
