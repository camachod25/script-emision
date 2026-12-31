"""Documento armado desde el ERP, listo para enviarse a la API."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

ESTADO_CONSOLIDACION_PENDIENTE = "P"


@dataclass
class Documento:
    pk_cliente: str
    ruc: str
    campos: dict[str, Any]
    totales: dict[str, Decimal] = field(default_factory=dict)
    detalles: list[dict] = field(default_factory=list)
    pagos: list[dict] = field(default_factory=list)
    info_adicional: list[dict] = field(default_factory=list)
    lleva_pagos: bool = True

    def to_payload(self) -> dict:
        payload = {
            **self.campos,
            "pk_cliente": self.pk_cliente,
            "estado_consolidacion": ESTADO_CONSOLIDACION_PENDIENTE,
            "detalles": self.detalles,
            "info_adicional": self.info_adicional,
        }
        if self.lleva_pagos:
            payload["pagos"] = self.pagos
        return _a_json(payload)


def _a_json(valor: Any) -> Any:
    if isinstance(valor, dict):
        return {k: _a_json(v) for k, v in valor.items() if v is not None}
    if isinstance(valor, list):
        return [_a_json(v) for v in valor]
    if isinstance(valor, Decimal):
        return float(valor)
    return valor
