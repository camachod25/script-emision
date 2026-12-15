"""Fakes en memoria de FuenteDocumentos y ApiEmision para los casos de uso."""

from __future__ import annotations

from datetime import datetime

from app.application.ports import ApiError, DocumentoEmitido, EstadoTarea, Rechazo
from app.domain.estados import CambioEstado
from app.domain.tipos import TIPOS
from tests.dominio_fixtures import cab, det, pag

FACT = TIPOS["facturas"]
RUC = "1790011674001"
RUC2 = "0990011674001"
AHORA = datetime(2026, 12, 14, 3, 0, 0)


class FakeFuente:
    def __init__(self) -> None:
        self.docs: dict[str, dict] = {}
        self.cambios: list[CambioEstado] = []
        self.no_reclamables: set[str] = set()
        self.falla_escritura: set[str] = set()
        self.falla_lectura = False

    def agregar(self, pk: str, ruc: str = RUC, estado: str = "PENDIENTE", cabecera=None, detalles=None, pagos=None):
        self.docs[pk] = {
            "estado": estado,
            "cab": cabecera or cab(pk_cliente=pk, ruc=ruc),
            "det": detalles if detalles is not None else [det(pk_cliente=pk)],
            "pag": pagos if pagos is not None else [pag(pk_cliente=pk)],
            "ruc": ruc,
        }

    def estado(self, pk: str) -> str:
        return self.docs[pk]["estado"]

    def tipos_activos(self):
        return [FACT]

    def pendientes(self, tipo, limite):
        if self.falla_lectura:
            raise RuntimeError("ORA-12541: no listener")
        return [dict(d["cab"]) for d in self.docs.values() if d["estado"] == "PENDIENTE"][:limite]

    def detalles(self, tipo, pks):
        return [f for pk in pks for f in self.docs[pk]["det"]]

    def pagos(self, tipo, pks):
        return [f for pk in pks for f in self.docs[pk]["pag"]]

    def info_adicional(self, tipo, pks):
        return []

    def reclamar(self, tipo, pk_cliente, fecha_proceso):
        d = self.docs.get(pk_cliente)
        if d is None or pk_cliente in self.no_reclamables or d["estado"] != "PENDIENTE":
            return False
        d["estado"] = "EN_PROCESO"
        return True

    def actualizar_estado(self, tipo, cambio):
        if cambio.pk_cliente in self.falla_escritura:
            raise RuntimeError("ORA-00001: unique constraint")
        d = self.docs.get(cambio.pk_cliente)
        if d is None:
            return 0
        d["estado"] = cambio.estado
        self.cambios.append(cambio)
        return 1

    def rucs_en_curso(self, tipo):
        return sorted({d["ruc"] for d in self.docs.values() if d["estado"] in ("EN_PROCESO", "RECIBIDA", "DEVUELTA")})


class FakeApi:
    def __init__(self, fuente: FakeFuente | None = None) -> None:
        self.fuente = fuente
        self.recibidos: list[tuple[str, list[str]]] = []
        self.emitidos: list[tuple[str, str, list[str]]] = []
        self.emitidos_docs: list[dict] = []
        self.rechazos: dict[str, str] = {}
        self.rechazos_extra: list[Rechazo] = []
        self.falla_recibir: Exception | None = None
        self.falla_emitir: Exception | None = None
        self.falla_emitir_lote: set[int] = set()
        self.estado_tarea = EstadoTarea("SUCCESS")
        self.estados_vistos_al_recibir: list[str] = []
        # consolidación
        self.emitidas: dict[str, list[DocumentoEmitido]] = {}
        self.mensajes: dict[str, str | None] = {}
        self.fechas: dict[str, datetime | None] = {}
        self.falla_consultar: set[str] = set()
        self.falla_consolidar: set[str] = set()
        self.falla_fecha: set[str] = set()
        self.falla_mensaje: set[str] = set()
        self.consolidados: list[tuple[str, str]] = []
        self.escrito_al_consolidar: list[bool] = []

    def recibir(self, tipo, ruc, documentos):
        if self.falla_recibir:
            raise self.falla_recibir
        pks = [d["pk_cliente"] for d in documentos]
        if self.fuente:
            self.estados_vistos_al_recibir += [self.fuente.estado(pk) for pk in pks]
        self.recibidos.append((ruc, pks))
        return [Rechazo(pk, self.rechazos[pk]) for pk in pks if pk in self.rechazos] + self.rechazos_extra

    def emitir(self, tipo, ruc, clave_firma, documentos):
        n = len(self.emitidos) + 1
        if self.falla_emitir or n in self.falla_emitir_lote:
            self.emitidos.append((ruc, clave_firma, []))
            raise self.falla_emitir or ApiError("HTTP 502")
        self.emitidos.append((ruc, clave_firma, [d["pk_cliente"] for d in documentos]))
        self.emitidos_docs += documentos
        return f"t-{n}"

    def esperar_tarea(self, tipo, task_id):
        return self.estado_tarea

    def consultar_emitidas(self, tipo, ruc):
        if ruc in self.falla_consultar:
            raise ApiError("HTTP 502")
        return list(self.emitidas.get(ruc, []))

    def mensaje_sri(self, tipo, ruc, clave_acceso):
        if clave_acceso in self.falla_mensaje:
            raise ApiError("HTTP 502")
        return self.mensajes.get(clave_acceso)

    def fecha_autorizacion(self, tipo, clave_acceso):
        if clave_acceso in self.falla_fecha:
            raise ApiError("XML no disponible")
        return self.fechas.get(clave_acceso)

    def consolidar(self, tipo, ruc, clave_acceso):
        if self.fuente is not None:
            self.escrito_al_consolidar.append(any(c.clave_acceso == clave_acceso for c in self.fuente.cambios))
        if clave_acceso in self.falla_consolidar:
            raise ApiError("HTTP 500")
        self.consolidados.append((ruc, clave_acceso))
