"""Estados del documento en el ERP y en la API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

# Valores propios del ERP
PENDIENTE = "PENDIENTE"
EN_PROCESO = "EN_PROCESO"
ERROR_ENVIO = "ERROR_ENVIO"

# Estados de la API que nunca se escriben en el ERP
API_PENDIENTE = "PENDIENTE"
API_XML_GENERADO = "XML_GENERADO"

ESTADOS_API_ESCRIBIBLES = frozenset({"RECIBIDA", "DEVUELTA", "AUTORIZADO", "NO AUTORIZADO"})
ESTADOS_CONSOLIDABLES = frozenset({"AUTORIZADO", "NO AUTORIZADO"})


@dataclass(frozen=True)
class CambioEstado:
    pk_cliente: str
    estado: str
    fecha_proceso: datetime
    mensaje: str | None = None
    clave_acceso: str | None = None
    fecha_autorizacion: datetime | None = None
    # solo para volver a PENDIENTE desde la consolidación: el ERP exige que el reclamo sea anterior a esta fecha
    reclamado_antes_de: datetime | None = None
