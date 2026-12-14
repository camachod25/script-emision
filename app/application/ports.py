"""Puertos que usan los casos de uso: el ERP (vía SQL) y la API de emisión."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from app.domain.estados import CambioEstado
from app.domain.tipos import TipoDocumento


class FuenteDocumentos(Protocol):
    def tipos_activos(self) -> list[TipoDocumento]: ...

    def pendientes(self, tipo: TipoDocumento, limite: int) -> list[dict]: ...

    def detalles(self, tipo: TipoDocumento, pks: list[str]) -> list[dict]: ...

    def pagos(self, tipo: TipoDocumento, pks: list[str]) -> list[dict]: ...

    def info_adicional(self, tipo: TipoDocumento, pks: list[str]) -> list[dict]: ...

    def reclamar(self, tipo: TipoDocumento, pk_cliente: str, fecha_proceso: datetime) -> bool: ...

    def actualizar_estado(self, tipo: TipoDocumento, cambio: CambioEstado) -> int: ...

    def rucs_en_curso(self, tipo: TipoDocumento) -> list[str]: ...
