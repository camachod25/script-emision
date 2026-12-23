"""Cliente HTTP de la API facturacion-electronica-emision."""

from __future__ import annotations

import base64
import logging
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Callable

import requests

from app.application.eventos import log_evento
from app.application.ports import ApiError, DocumentoEmitido, EstadoTarea, Rechazo
from app.domain.tipos import TipoDocumento

_ESTADOS_EN_CURSO = ("PENDING", "STARTED", "RETRY")


class _Reintentable(Exception):
    def __init__(self, mensaje: str, status: int | None = None) -> None:
        super().__init__(mensaje)
        self.status = status


class HttpApiEmision:
    def __init__(
        self,
        base_url: str,
        run_id: str,
        logger: logging.Logger,
        timeout: float,
        poll_segundos: float,
        poll_timeout: float,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        reintentos: int = 3,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.run_id = run_id
        self.logger = logger
        self.timeout = timeout
        self.poll_segundos = poll_segundos
        self.poll_timeout = poll_timeout
        self.session = session or requests.Session()
        self.sleep = sleep
        self.monotonic = monotonic
        self.reintentos = max(1, reintentos)
        self.llamadas_ok = 0
        self.llamadas_fallidas = 0
        self._n = 0

    # ------------------------------------------------------------------ operaciones

    def recibir(self, tipo: TipoDocumento, ruc: str, documentos: list[dict]) -> list[Rechazo]:
        data = self._data(self._llamar("POST", tipo, "recibir", json={"ruc": ruc, tipo.clave_lista: documentos}))
        rechazos = []
        for e in data.get("errors") or []:
            pk = e.get("documento")
            rechazos.append(Rechazo(str(pk) if pk not in (None, "") else None, str(e.get("error") or "")))
        return rechazos

    def emitir(self, tipo: TipoDocumento, ruc: str, clave_firma: str | None, documentos: list[dict]) -> str:
        body: dict = {"ruc": ruc, tipo.clave_lista: documentos}
        if clave_firma:  # sin clave, la API usa la guardada de la empresa
            body["clave_firma"] = clave_firma
        # No idempotente: solo se reintenta si no se llegó a conectar (la tarea podría encolarse dos veces)
        task_id = self._data(self._llamar("POST", tipo, "emitir", idempotente=False, json=body)).get("task_id")
        if not task_id:
            raise ApiError("La API no devolvió task_id al emitir")
        return str(task_id)

    def esperar_tarea(self, tipo: TipoDocumento, task_id: str) -> EstadoTarea:
        inicio = self.monotonic()
        while True:
            respuesta = self._llamar("GET", tipo, f"emitir/estado/{task_id}", aceptar=(500,))
            data = self._json(respuesta).get("data") or {}
            state = str(data.get("state") or "")
            if respuesta.status_code == 500 or state == "FAILURE":
                return EstadoTarea("FAILURE", str(data.get("error") or "la tarea de emisión falló"))
            if state == "SUCCESS":
                return EstadoTarea("SUCCESS")
            if state and state not in _ESTADOS_EN_CURSO:
                return EstadoTarea("FAILURE", f"estado inesperado de la tarea: {state}")
            if self.monotonic() - inicio >= self.poll_timeout:
                return EstadoTarea("TIMEOUT", f"la tarea sigue en {state or 'curso'} tras {self.poll_timeout:.0f} s")
            self.sleep(self.poll_segundos)

    def consultar_emitidas(self, tipo: TipoDocumento, ruc: str) -> list[DocumentoEmitido]:
        data = self._data(self._llamar("POST", tipo, "consultar-emitidas", json={"ruc": ruc}))
        documentos = []
        for d in data.get("facturas") or []:  # la API usa "facturas" para todos los tipos
            pk = d.get("pk_cliente")
            documentos.append(DocumentoEmitido(
                clave_acceso=str(d.get("clave_acceso") or ""),
                pk_cliente=str(pk).strip() if pk not in (None, "") else None,
                estado_sri=str(d.get("estado_sri") or ""),
            ))
        return documentos

    def mensaje_sri(self, tipo: TipoDocumento, ruc: str, clave_acceso: str) -> str | None:
        data = self._data(self._llamar("GET", tipo, "listar", params={"ruc": ruc, "clave_acceso": clave_acceso}))
        items = data.get("items") or []
        return items[0].get("mensaje_sri") if items else None

    def fecha_autorizacion(self, tipo: TipoDocumento, clave_acceso: str) -> datetime | None:
        data = self._data(self._llamar("GET", tipo, "xml", params={"clave_acceso": clave_acceso}))
        contenido = data.get("xml")
        if not contenido:
            return None
        try:
            raiz = ET.fromstring(base64.b64decode(contenido))
        except Exception as exc:
            raise ApiError(f"XML autorizado ilegible: {exc}") from exc
        for elemento in raiz.iter():
            if elemento.tag.rsplit("}", 1)[-1] == "fechaAutorizacion" and (elemento.text or "").strip():
                try:
                    return datetime.fromisoformat(elemento.text.strip()).replace(tzinfo=None)
                except ValueError as exc:
                    raise ApiError(f"fechaAutorizacion inválida: {elemento.text!r}") from exc
        return None

    def consolidar(self, tipo: TipoDocumento, ruc: str, clave_acceso: str) -> None:
        self._data(self._llamar("POST", tipo, "consolidar", json={"ruc": ruc, "clave_acceso": clave_acceso}))

    # ------------------------------------------------------------------ HTTP

    def _llamar(self, metodo: str, tipo: TipoDocumento, accion: str, aceptar: tuple[int, ...] = (),
                idempotente: bool = True, **kwargs) -> requests.Response:
        url = f"{self.base_url}/api/emitidos/{tipo.url}/{accion}"
        ultimo: _Reintentable | None = None
        for intento in range(1, self.reintentos + 1):
            try:
                respuesta = self._una_llamada(metodo, url, accion, tipo, aceptar, idempotente, **kwargs)
                self.llamadas_ok += 1
                return respuesta
            except _Reintentable as exc:
                ultimo = exc
                if intento < self.reintentos:
                    espera = 2 ** (intento - 1)
                    log_evento(self.logger, logging.WARNING, "api.reintento",
                               f"{metodo} {accion} falló ({exc}); reintento {intento + 1} en {espera} s",
                               tipo=tipo.url)
                    self.sleep(espera)
            except ApiError:
                self.llamadas_fallidas += 1
                raise
        self.llamadas_fallidas += 1
        raise ApiError(f"{metodo} {accion}: {ultimo}", getattr(ultimo, "status", None))

    def _una_llamada(self, metodo, url, accion, tipo, aceptar, idempotente, **kwargs) -> requests.Response:
        self._n += 1
        headers = {"X-Request-ID": f"{self.run_id}-{self._n}"}
        inicio = time.perf_counter()
        try:
            respuesta = self.session.request(metodo, url, headers=headers, timeout=self.timeout, **kwargs)
        except requests.ReadTimeout as exc:
            if not idempotente:
                raise ApiError(f"{metodo} {accion}: sin respuesta (pudo haberse procesado): {exc}",
                               ambiguo=True) from exc
            raise _Reintentable(f"sin respuesta de la API: {exc}") from exc
        except (requests.ConnectionError, requests.Timeout) as exc:
            raise _Reintentable(f"sin conexión con la API: {exc}") from exc
        except requests.RequestException as exc:
            raise ApiError(f"{metodo} {accion}: {exc}") from exc
        ms = int((time.perf_counter() - inicio) * 1000)
        log_evento(self.logger, logging.DEBUG, "api.request", f"{metodo} {accion} -> {respuesta.status_code} ({ms} ms)",
                   tipo=tipo.url, request_id=headers["X-Request-ID"])
        status = respuesta.status_code
        if status in aceptar:
            return respuesta
        if status >= 500 and not idempotente:
            raise ApiError(f"{metodo} {accion}: HTTP {status}: {self._mensaje_error(respuesta)}", status, ambiguo=True)
        if status >= 500:
            raise _Reintentable(f"HTTP {status}: {self._mensaje_error(respuesta)}", status)
        if status >= 400:
            raise ApiError(f"{metodo} {accion}: {self._mensaje_error(respuesta)}", status)
        return respuesta

    @staticmethod
    def _json(respuesta: requests.Response) -> dict[str, Any]:
        try:
            cuerpo = respuesta.json()
        except ValueError:
            raise ApiError(f"la API respondió sin JSON (HTTP {respuesta.status_code})", respuesta.status_code) from None
        if not isinstance(cuerpo, dict):
            raise ApiError("la API respondió un JSON inesperado", respuesta.status_code)
        return cuerpo

    def _data(self, respuesta: requests.Response) -> dict[str, Any]:
        cuerpo = self._json(respuesta)
        if cuerpo.get("status") == "error":
            raise ApiError(self._mensaje_error(respuesta), respuesta.status_code)
        data = cuerpo.get("data")
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _mensaje_error(respuesta: requests.Response) -> str:
        try:
            cuerpo = respuesta.json()
            error = cuerpo.get("error") if isinstance(cuerpo, dict) else None
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])
            if isinstance(error, str):
                return error
        except ValueError:
            pass
        return f"HTTP {respuesta.status_code}"
