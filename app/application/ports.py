"""Puertos que usan los casos de uso: el ERP (vía SQL) y la API de emisión."""

from __future__ import annotations

from dataclasses import dataclass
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


class ApiError(Exception):
    """Falla al hablar con la API de emisión (red, 4xx/5xx, respuesta inválida).

    `ambiguo`: la petición pudo haber llegado y procesarse (timeout de lectura o 5xx en una operación no idempotente).
    """

    def __init__(self, mensaje: str, status: int | None = None, ambiguo: bool = False) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.status = status
        self.ambiguo = ambiguo


@dataclass(frozen=True)
class Rechazo:
    pk_cliente: str | None
    error: str


@dataclass(frozen=True)
class EstadoTarea:
    state: str  # SUCCESS | FAILURE | TIMEOUT
    error: str | None = None


@dataclass(frozen=True)
class DocumentoEmitido:
    clave_acceso: str
    pk_cliente: str | None
    estado_sri: str


class ApiEmision(Protocol):
    def recibir(self, tipo: TipoDocumento, ruc: str, documentos: list[dict]) -> list[Rechazo]: ...

    def emitir(self, tipo: TipoDocumento, ruc: str, clave_firma: str | None, documentos: list[dict]) -> str:
        """clave_firma None: la API usa la clave guardada de la empresa (y rechaza si no tiene)."""
        ...

    def esperar_tarea(self, tipo: TipoDocumento, task_id: str) -> EstadoTarea: ...

    def consultar_emitidas(self, tipo: TipoDocumento, ruc: str) -> list[DocumentoEmitido]: ...

    def mensaje_sri(self, tipo: TipoDocumento, ruc: str, clave_acceso: str) -> str | None: ...

    def fecha_autorizacion(self, tipo: TipoDocumento, clave_acceso: str) -> datetime | None: ...

    def consolidar(self, tipo: TipoDocumento, ruc: str, clave_acceso: str) -> None: ...
