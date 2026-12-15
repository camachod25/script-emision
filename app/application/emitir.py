"""Caso de uso: emitir los documentos pendientes del ERP a través de la API (spec §5.2)."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from app.application.eventos import log_evento
from app.application.ports import ApiEmision, ApiError, FuenteDocumentos
from app.domain.cuadre import validar_cuadre
from app.domain.documento import Documento
from app.domain.ensamblado import armar_documentos, clave_pk
from app.domain.estados import ERROR_ENVIO, PENDIENTE, CambioEstado
from app.domain.texto import recortar_bytes
from app.domain.tipos import TipoDocumento


@dataclass
class ResumenEmision:
    leidas: int = 0
    reclamadas: int = 0
    no_cuadran: int = 0
    rechazadas: int = 0
    enviadas: int = 0
    devueltas_a_pendiente: int = 0
    rucs_tocados: set[str] = field(default_factory=set)
    rucs_en_vuelo: set[str] = field(default_factory=set)


class EmitirPendientes:
    def __init__(
        self,
        fuente: FuenteDocumentos,
        api: ApiEmision,
        claves_firma: dict[str, str],
        lote_maximo: int,
        lote_emision: int,
        max_mensaje: int,
        reloj: Callable[[], datetime],
        logger: logging.Logger,
    ) -> None:
        self.fuente = fuente
        self.api = api
        self.claves_firma = claves_firma
        self.lote_maximo = lote_maximo
        self.lote_emision = max(1, lote_emision)
        self.max_mensaje = max_mensaje
        self.reloj = reloj
        self.logger = logger

    def ejecutar(self, tipo: TipoDocumento) -> ResumenEmision:
        r = ResumenEmision()
        self._tipo = tipo
        self._fecha = self.reloj()
        self._log(logging.INFO, "emitir.inicio", "Inicia la emisión de pendientes")

        try:
            cabeceras = self.fuente.pendientes(tipo, self.lote_maximo)
        except Exception as exc:
            self._log(logging.ERROR, "emitir.leer.error", f"No se pudieron leer los pendientes: {exc}", exc_info=True)
            return r
        r.leidas = len(cabeceras)

        reclamadas = []
        for cabecera in cabeceras:
            pk = clave_pk(cabecera["pk_cliente"])
            try:
                if self.fuente.reclamar(tipo, pk, self._fecha):
                    reclamadas.append(cabecera)
                else:
                    self._log(logging.WARNING, "emitir.reclamo_fallido",
                              "El documento ya no está PENDIENTE (otra ejecución lo tomó)", pk_cliente=pk)
            except Exception as exc:
                self._log(logging.ERROR, "emitir.reclamo.error", f"No se pudo marcar EN_PROCESO: {exc}",
                          pk_cliente=pk, exc_info=True)
        r.reclamadas = len(reclamadas)

        if reclamadas:
            documentos = self._armar(reclamadas, r)
            for ruc, docs in self._por_ruc(documentos, r).items():
                self._emitir_ruc(ruc, docs, r)

        self._log(
            logging.INFO, "emitir.fin",
            f"Emisión terminada: leídas={r.leidas} reclamadas={r.reclamadas} no_cuadran={r.no_cuadran} "
            f"rechazadas={r.rechazadas} enviadas={r.enviadas} devueltas_a_pendiente={r.devueltas_a_pendiente}",
        )
        return r

    # ------------------------------------------------------------------ pasos

    def _armar(self, cabeceras: list[dict], r: ResumenEmision) -> list[Documento]:
        pks = [clave_pk(c["pk_cliente"]) for c in cabeceras]
        try:
            detalles = self.fuente.detalles(self._tipo, pks)
            pagos = self.fuente.pagos(self._tipo, pks)
            info = self.fuente.info_adicional(self._tipo, pks)
        except Exception as exc:
            self._log(logging.ERROR, "emitir.leer.error", f"No se pudieron leer las líneas/pagos: {exc}", exc_info=True)
            for pk in pks:
                self._volver_a_pendiente(pk, r)
            return []

        validos = []
        for doc in armar_documentos(cabeceras, detalles, pagos, info):
            errores = validar_cuadre(doc)
            if not doc.ruc:
                errores.insert(0, "el documento no tiene ruc del emisor")
            if errores:
                r.no_cuadran += 1
                mensaje = "; ".join(errores)
                self._log(logging.WARNING, "emitir.no_cuadra", f"No se envía: {mensaje}",
                          ruc=doc.ruc or None, pk_cliente=doc.pk_cliente)
                self._marcar(doc.pk_cliente, ERROR_ENVIO, mensaje)
            else:
                validos.append(doc)
        return validos

    def _por_ruc(self, documentos: list[Documento], r: ResumenEmision) -> dict[str, list[Documento]]:
        grupos: dict[str, list[Documento]] = defaultdict(list)
        for doc in documentos:
            grupos[doc.ruc].append(doc)
        con_clave = {}
        for ruc, docs in grupos.items():
            if self.claves_firma.get(ruc):
                con_clave[ruc] = docs
                continue
            self._log(logging.WARNING, "emitir.sin_clave_firma",
                      f"No hay CLAVE_FIRMA_{ruc} configurada: {len(docs)} documento(s) vuelven a PENDIENTE", ruc=ruc)
            for doc in docs:
                self._volver_a_pendiente(doc.pk_cliente, r)
        return con_clave

    def _emitir_ruc(self, ruc: str, documentos: list[Documento], r: ResumenEmision) -> None:
        for i in range(0, len(documentos), self.lote_emision):
            lote = documentos[i:i + self.lote_emision]
            try:
                self._emitir_lote(ruc, lote, r, numero=i // self.lote_emision + 1)
            except Exception as exc:
                self._log(logging.ERROR, "emitir.lote.error", f"Error inesperado en el lote: {exc}",
                          ruc=ruc, exc_info=True)

    def _emitir_lote(self, ruc: str, lote: list[Documento], r: ResumenEmision, numero: int) -> None:
        r.rucs_tocados.add(ruc)
        payloads = {doc.pk_cliente: doc.to_payload() for doc in lote}

        try:
            rechazos = self.api.recibir(self._tipo, ruc, list(payloads.values()))
        except ApiError as exc:
            self._log(logging.ERROR, "emitir.recibir.error",
                      f"Falló recibir; {len(payloads)} documento(s) vuelven a PENDIENTE: {exc}", ruc=ruc, lote=numero)
            for pk in payloads:
                self._volver_a_pendiente(pk, r)
            return

        rechazados = set()
        for rechazo in rechazos:
            if rechazo.pk_cliente in payloads and rechazo.pk_cliente not in rechazados:
                rechazados.add(rechazo.pk_cliente)
                r.rechazadas += 1
                self._log(logging.WARNING, "emitir.recibir.rechazada", rechazo.error, ruc=ruc,
                          pk_cliente=rechazo.pk_cliente)
                self._marcar(rechazo.pk_cliente, ERROR_ENVIO, rechazo.error)
            else:
                self._log(logging.WARNING, "emitir.recibir.rechazo_sin_documento",
                          f"Rechazo de la API sin documento del lote: {rechazo.error}", ruc=ruc,
                          pk_cliente=rechazo.pk_cliente)

        aceptados = {pk: p for pk, p in payloads.items() if pk not in rechazados}
        if not aceptados:
            return

        try:
            task_id = self.api.emitir(self._tipo, ruc, self.claves_firma[ruc], list(aceptados.values()))
        except ApiError as exc:
            if exc.ambiguo:
                # la API pudo haber encolado la tarea: quedan EN_PROCESO y la consolidación decide
                self._log(logging.ERROR, "emitir.emitir.ambiguo",
                          f"emitir sin respuesta clara; {len(aceptados)} documento(s) quedan EN_PROCESO: {exc}",
                          ruc=ruc, lote=numero)
                r.rucs_en_vuelo.add(ruc)
                return
            self._log(logging.ERROR, "emitir.emitir.error",
                      f"Falló emitir; {len(aceptados)} documento(s) vuelven a PENDIENTE: {exc}", ruc=ruc, lote=numero)
            for pk in aceptados:
                self._volver_a_pendiente(pk, r)
            return
        r.enviadas += len(aceptados)
        self._log(logging.INFO, "emitir.lote", f"Lote enviado: {len(aceptados)} documento(s)",
                  ruc=ruc, lote=numero, task_id=task_id)

        try:
            estado = self.api.esperar_tarea(self._tipo, task_id)
        except ApiError as exc:
            self._log(logging.WARNING, "emitir.tarea.timeout", f"No se pudo seguir la tarea: {exc}",
                      ruc=ruc, task_id=task_id)
            r.rucs_en_vuelo.add(ruc)
            return
        if estado.state == "FAILURE":
            self._log(logging.ERROR, "emitir.tarea.failure", f"La tarea de emisión falló: {estado.error}",
                      ruc=ruc, task_id=task_id)
        elif estado.state == "TIMEOUT":
            self._log(logging.WARNING, "emitir.tarea.timeout", estado.error or "tiempo de espera agotado",
                      ruc=ruc, task_id=task_id)
            r.rucs_en_vuelo.add(ruc)
        else:
            self._log(logging.INFO, "emitir.tarea.fin", "Tarea de emisión terminada", ruc=ruc, task_id=task_id)

    # ------------------------------------------------------------------ apoyo

    def _volver_a_pendiente(self, pk: str, r: ResumenEmision) -> None:
        if self._marcar(pk, PENDIENTE, None):
            r.devueltas_a_pendiente += 1

    def _marcar(self, pk: str, estado: str, mensaje: str | None) -> bool:
        if mensaje is not None:
            mensaje = recortar_bytes(mensaje, self.max_mensaje)
        try:
            self.fuente.actualizar_estado(self._tipo, CambioEstado(pk, estado, self._fecha, mensaje=mensaje))
            return True
        except Exception as exc:
            self._log(logging.ERROR, "emitir.escritura.error", f"No se pudo guardar el estado {estado}: {exc}",
                      pk_cliente=pk, exc_info=True)
            return False

    def _log(self, nivel: int, evento: str, mensaje: str, exc_info: bool = False, **ctx) -> None:
        log_evento(self.logger, nivel, evento, mensaje, tipo=self._tipo.url, exc_info=exc_info, **ctx)
