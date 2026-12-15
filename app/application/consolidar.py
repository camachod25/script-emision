"""Caso de uso: llevar al ERP el resultado de los documentos emitidos y consolidarlos (spec §5.3)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from app.application.eventos import log_evento
from app.application.ports import ApiEmision, ApiError, DocumentoEmitido, FuenteDocumentos
from app.domain.estados import (
    API_PENDIENTE,
    API_XML_GENERADO,
    ESTADOS_API_ESCRIBIBLES,
    ESTADOS_CONSOLIDABLES,
    PENDIENTE,
    CambioEstado,
)
from app.domain.texto import recortar_bytes
from app.domain.tipos import TipoDocumento


@dataclass
class ResumenConsolidacion:
    revisados: int = 0
    actualizados: int = 0
    consolidados: int = 0
    autorizados: int = 0
    no_autorizados: int = 0
    devueltos_a_pendiente: int = 0
    sin_documento: int = 0
    errores: int = 0


class ConsolidarEmitidos:
    def __init__(
        self,
        fuente: FuenteDocumentos,
        api: ApiEmision,
        max_mensaje: int,
        reloj: Callable[[], datetime],
        logger: logging.Logger,
        reenvio_minutos: int = 180,
    ) -> None:
        self.reenvio_minutos = reenvio_minutos
        self.fuente = fuente
        self.api = api
        self.max_mensaje = max_mensaje
        self.reloj = reloj
        self.logger = logger

    def ejecutar(
        self,
        tipo: TipoDocumento,
        rucs_extra: set[str] = frozenset(),
        rucs_en_vuelo: set[str] = frozenset(),
    ) -> ResumenConsolidacion:
        r = ResumenConsolidacion()
        self._tipo = tipo
        self._fecha = self.reloj()
        try:
            rucs = set(self.fuente.rucs_en_curso(tipo))
        except Exception as exc:
            self._log(logging.ERROR, "consolidar.leer.error", f"No se pudieron leer los RUC en curso: {exc}",
                      exc_info=True)
            rucs = set()
            r.errores += 1
        rucs |= set(rucs_extra)
        self._log(logging.INFO, "consolidar.inicio", f"Consolidación de {len(rucs)} RUC(s)")

        for ruc in sorted(rucs):
            try:
                emitidos = self.api.consultar_emitidas(tipo, ruc)
            except ApiError as exc:
                r.errores += 1
                self._log(logging.ERROR, "consolidar.consultar.error", f"Falló consultar-emitidas: {exc}", ruc=ruc)
                continue
            for doc in emitidos:
                r.revisados += 1
                try:
                    self._procesar(ruc, doc, ruc in rucs_en_vuelo, r)
                except Exception as exc:
                    r.errores += 1
                    self._log(logging.ERROR, "consolidar.documento.error", f"Error inesperado: {exc}", ruc=ruc,
                              pk_cliente=doc.pk_cliente, clave_acceso=doc.clave_acceso, exc_info=True)

        self._log(
            logging.INFO, "consolidar.fin",
            f"Consolidación terminada: revisados={r.revisados} actualizados={r.actualizados} "
            f"autorizados={r.autorizados} no_autorizados={r.no_autorizados} consolidados={r.consolidados} "
            f"devueltos_a_pendiente={r.devueltos_a_pendiente} sin_documento={r.sin_documento} errores={r.errores}",
        )
        return r

    def _procesar(self, ruc: str, doc: DocumentoEmitido, en_vuelo: bool, r: ResumenConsolidacion) -> None:
        ctx = {"ruc": ruc, "pk_cliente": doc.pk_cliente, "clave_acceso": doc.clave_acceso}
        estado = doc.estado_sri

        if estado == API_PENDIENTE:
            if en_vuelo or not doc.pk_cliente:
                return
            # con la clave: el SQL verifica que el documento sea de este ERP antes de devolverlo a PENDIENTE
            # y solo si se reclamó hace más de reenvio_minutos: otra ejecución puede tener su tarea todavía en cola
            cambio = CambioEstado(doc.pk_cliente, PENDIENTE, self._fecha, clave_acceso=doc.clave_acceso or None,
                                  reclamado_antes_de=self._fecha - timedelta(minutes=self.reenvio_minutos))
            if self._escribir(cambio, ctx, r):
                r.devueltos_a_pendiente += 1
                self._log(logging.INFO, "consolidar.reenvio",
                          "La API no llegó a generar el XML: vuelve a PENDIENTE para reenviarse", **ctx)
            return
        if estado == API_XML_GENERADO:
            return  # la API lo envía sola al SRI
        if estado not in ESTADOS_API_ESCRIBIBLES:
            self._log(logging.WARNING, "consolidar.estado_desconocido",
                      f"Estado de la API no previsto ({estado!r}): no se escribe ni se consolida", **ctx)
            return
        if not doc.pk_cliente:
            r.sin_documento += 1
            self._log(logging.WARNING, "consolidar.sin_documento", "Documento de la API sin pk_cliente", **ctx)
            return

        mensaje, mensaje_ok = self._mensaje(ruc, doc, ctx)
        fecha_aut, fecha_ok = self._fecha_autorizacion(doc, ctx) if estado == "AUTORIZADO" else (None, True)
        cambio = CambioEstado(doc.pk_cliente, estado, self._fecha, mensaje=mensaje,
                              clave_acceso=doc.clave_acceso or None, fecha_autorizacion=fecha_aut)
        if not self._escribir(cambio, ctx, r):
            return
        r.actualizados += 1

        if estado == "AUTORIZADO":
            r.autorizados += 1
            self._log(logging.INFO, "consolidar.estado", "AUTORIZADO", **ctx)
        elif estado == "NO AUTORIZADO":
            r.no_autorizados += 1
            self._log(logging.WARNING, "consolidar.no_autorizado", mensaje or "NO AUTORIZADO", **ctx)
        elif estado == "DEVUELTA":
            self._log(logging.WARNING, "consolidar.devuelta", mensaje or "DEVUELTA", **ctx)
        else:
            self._log(logging.INFO, "consolidar.estado", estado, **ctx)

        if estado in ESTADOS_CONSOLIDABLES and not (mensaje_ok and fecha_ok):
            # consolidar lo sacaría de consultar-emitidas y el dato faltante no se completaría nunca
            self._log(logging.WARNING, "consolidar.pospuesto",
                      "Guardado sin mensaje o fecha de autorización: se consolida en la próxima pasada", **ctx)
        elif estado in ESTADOS_CONSOLIDABLES:
            try:
                self.api.consolidar(self._tipo, ruc, doc.clave_acceso)
                r.consolidados += 1
            except ApiError as exc:
                r.errores += 1
                self._log(logging.ERROR, "consolidar.consolidar.error",
                          f"Guardado en el ERP pero no se pudo consolidar (se reintenta en la próxima pasada): {exc}",
                          **ctx)

    def _escribir(self, cambio: CambioEstado, ctx: dict, r: ResumenConsolidacion) -> bool:
        try:
            filas = self.fuente.actualizar_estado(self._tipo, cambio)
        except Exception as exc:
            r.errores += 1
            self._log(logging.ERROR, "consolidar.escritura.error", f"No se pudo guardar en el ERP: {exc}",
                      exc_info=True, **ctx)
            return False
        if filas == 0:
            r.sin_documento += 1
            self._log(logging.WARNING, "consolidar.sin_documento",
                      "El pk_cliente no existe en el ERP: no se guarda ni se consolida", **ctx)
            return False
        return True

    def _mensaje(self, ruc: str, doc: DocumentoEmitido, ctx: dict) -> tuple[str | None, bool]:
        """(mensaje, se_pudo_consultar)."""
        try:
            mensaje = self.api.mensaje_sri(self._tipo, ruc, doc.clave_acceso)
        except ApiError as exc:
            self._log(logging.WARNING, "consolidar.mensaje.error", f"No se pudo obtener el mensaje del SRI: {exc}", **ctx)
            return None, False
        return (recortar_bytes(mensaje, self.max_mensaje) if mensaje else None), True

    def _fecha_autorizacion(self, doc: DocumentoEmitido, ctx: dict) -> tuple[datetime | None, bool]:
        """(fecha, se_pudo_consultar)."""
        try:
            return self.api.fecha_autorizacion(self._tipo, doc.clave_acceso), True
        except ApiError as exc:
            self._log(logging.WARNING, "consolidar.fecha.error", f"No se pudo obtener la fecha de autorización: {exc}",
                      **ctx)
            return None, False

    def _log(self, nivel: int, evento: str, mensaje: str, exc_info: bool = False, **ctx) -> None:
        log_evento(self.logger, nivel, evento, mensaje, tipo=self._tipo.url, exc_info=exc_info, **ctx)
