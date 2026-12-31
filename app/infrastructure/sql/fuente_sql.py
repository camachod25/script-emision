"""FuenteDocumentos sobre cualquier motor: ejecuta los .sql del perfil con SQLAlchemy."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.engine import Engine

from app.domain.estados import CambioEstado
from app.domain.tipos import TipoDocumento
from app.infrastructure.sql.cargador import CargadorSql
from app.infrastructure.sql.contrato import preparar

TAMANO_LOTE_IN = 1000  # Oracle no admite más de 1000 elementos en IN (...)


class SqlFuenteDocumentos:
    def __init__(self, engine: Engine, cargador: CargadorSql) -> None:
        self.engine = engine
        self.cargador = cargador

    def tipos_activos(self) -> list[TipoDocumento]:
        return self.cargador.tipos_activos()

    def _sql(self, tipo: TipoDocumento, nombre: str) -> str:
        sql = self.cargador.sentencia(tipo, nombre)
        if sql is None:
            raise FileNotFoundError(f"Falta {self.cargador.ruta(tipo, nombre)}")
        return sql

    def _consultar(self, sql: str, params: dict, limite: int | None = None) -> list[dict]:
        with self.engine.connect() as cx:
            resultado = cx.execute(preparar(sql), params)
            filas = resultado.fetchmany(limite) if limite is not None else resultado.fetchall()
            claves = [k.lower() for k in resultado.keys()]
        return [dict(zip(claves, fila)) for fila in filas]

    def _por_lotes(self, tipo: TipoDocumento, nombre: str, pks: list[str]) -> list[dict]:
        if not pks:
            return []
        sql = self._sql(tipo, nombre)
        filas: list[dict] = []
        for i in range(0, len(pks), TAMANO_LOTE_IN):
            filas.extend(self._consultar(sql, {"pks": list(pks[i:i + TAMANO_LOTE_IN])}))
        return filas

    def pendientes(self, tipo: TipoDocumento, limite: int) -> list[dict]:
        return self._consultar(self._sql(tipo, "pendientes"), {}, limite=limite)

    def detalles(self, tipo: TipoDocumento, pks: list[str]) -> list[dict]:
        return self._por_lotes(tipo, "detalles", pks)

    def pagos(self, tipo: TipoDocumento, pks: list[str]) -> list[dict]:
        if not tipo.lleva_pagos:
            return []
        return self._por_lotes(tipo, "pagos", pks)

    def info_adicional(self, tipo: TipoDocumento, pks: list[str]) -> list[dict]:
        if self.cargador.sentencia(tipo, "info_adicional") is None:
            return []
        return self._por_lotes(tipo, "info_adicional", pks)

    def rucs_en_curso(self, tipo: TipoDocumento) -> list[str]:
        return [str(f["ruc"]).strip() for f in self._consultar(self._sql(tipo, "rucs_en_curso"), {}) if f["ruc"]]

    def _escribir(self, sql: str, params: dict) -> int:
        with self.engine.begin() as cx:
            return cx.execute(preparar(sql), params).rowcount

    def reclamar(self, tipo: TipoDocumento, pk_cliente: str, fecha_proceso: datetime) -> bool:
        return self._escribir(
            self._sql(tipo, "reclamar"), {"pk_cliente": pk_cliente, "fecha_proceso": fecha_proceso}
        ) == 1

    def actualizar_estado(self, tipo: TipoDocumento, cambio: CambioEstado) -> int:
        return self._escribir(self._sql(tipo, "actualizar_estado"), {
            "pk_cliente": cambio.pk_cliente,
            "estado": cambio.estado,
            "mensaje": cambio.mensaje,
            "clave_acceso": cambio.clave_acceso,
            "fecha_autorizacion": cambio.fecha_autorizacion,
            "fecha_proceso": cambio.fecha_proceso,
            "reclamado_antes_de": cambio.reclamado_antes_de,
        })
