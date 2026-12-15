"""Logs a archivo diario (script-emision-AAAA-MM-DD.log) y stdout, con purga por antigüedad."""

from __future__ import annotations

import logging
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from sqlalchemy.engine import make_url

from app.application.eventos import LOGGER_NAME, log_evento
from app.infrastructure.config import Settings

PREFIJO = "script-emision"


class DailyFileHandler(logging.Handler):
    """Escribe en <prefijo>-<AAAA-MM-DD>.log según la fecha de cada registro."""

    def __init__(self, directorio: Path, prefijo: str = PREFIJO, hoy: Callable[[], date] = date.today) -> None:
        super().__init__()
        self.directorio = Path(directorio)
        self.prefijo = prefijo
        self.hoy = hoy
        self._fecha: date | None = None
        self._stream = None

    def _archivo_del_dia(self):
        fecha = self.hoy()
        if fecha != self._fecha or self._stream is None:
            if self._stream is not None:
                self._stream.close()
            self.directorio.mkdir(parents=True, exist_ok=True)
            ruta = self.directorio / f"{self.prefijo}-{fecha.isoformat()}.log"
            self._stream = open(ruta, "a", encoding="utf-8")
            self._fecha = fecha
        return self._stream

    def emit(self, record: logging.LogRecord) -> None:
        try:
            texto = self.format(record)
            self.acquire()
            try:
                stream = self._archivo_del_dia()
                stream.write(texto + "\n")
                stream.flush()
            finally:
                self.release()
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        self.acquire()
        try:
            if self._stream is not None:
                self._stream.close()
                self._stream = None
        finally:
            self.release()
        super().close()


class LineaFormatter(logging.Formatter):
    """fecha | NIVEL | run=<id> | tipo | evento | k=v ... | mensaje  (+ traza en líneas siguientes)."""

    def __init__(self, run_id: str) -> None:
        super().__init__()
        self.run_id = run_id

    def format(self, record: logging.LogRecord) -> str:
        fecha = datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
        ctx = getattr(record, "ctx", None) or {}
        contexto = " ".join(f"{k}={_una_linea(str(v))}" for k, v in ctx.items()) or "-"
        linea = " | ".join((
            fecha,
            f"{record.levelname:<7}",
            f"run={self.run_id}",
            getattr(record, "tipo", "-"),
            getattr(record, "evento", "-"),
            contexto,
            _una_linea(record.getMessage()),
        ))
        if record.exc_info:
            linea += "\n" + self.formatException(record.exc_info)
        return linea


class FiltroSecretos(logging.Filter):
    """Reemplaza los secretos por *** en el mensaje y en el contexto."""

    def __init__(self, secretos: list[str]) -> None:
        super().__init__()
        variantes = {v for s in secretos if s for v in (s, quote(s, safe=""))}
        # Solo como "palabra" completa: una contraseña corta no deforma otras palabras del log.
        self._patrones = [
            re.compile(rf"(?<![A-Za-z0-9]){re.escape(v)}(?![A-Za-z0-9])")
            for v in sorted(variantes, key=len, reverse=True)
        ]
        self.secretos = sorted(variantes)

    def _limpiar(self, texto: str) -> str:
        for patron in self._patrones:
            texto = patron.sub("***", texto)
        return texto

    def filter(self, record: logging.LogRecord) -> bool:
        if self.secretos:
            record.msg = self._limpiar(record.getMessage())
            record.args = None
            ctx = getattr(record, "ctx", None)
            if ctx:
                record.ctx = {k: self._limpiar(str(v)) for k, v in ctx.items()}
        return True


_NOMBRE_LOG = re.compile(r"^(?P<prefijo>.+)-(?P<fecha>\d{4}-\d{2}-\d{2})\.log$")


def purgar_logs(directorio: Path, retencion_dias: int, hoy: date, prefijo: str = PREFIJO) -> int:
    """Borra los <prefijo>-AAAA-MM-DD.log más antiguos que la retención (por la fecha del nombre)."""
    if retencion_dias <= 0 or not Path(directorio).is_dir():
        return 0
    limite = hoy - timedelta(days=retencion_dias)
    borrados = 0
    for ruta in Path(directorio).iterdir():
        m = _NOMBRE_LOG.match(ruta.name)
        if not m or m.group("prefijo") != prefijo or not ruta.is_file():
            continue
        try:
            fecha = date.fromisoformat(m.group("fecha"))
        except ValueError:
            continue
        if fecha < limite:
            ruta.unlink()
            borrados += 1
    return borrados


def enmascarar_url(url: str) -> str:
    try:
        return make_url(url).render_as_string(hide_password=True)
    except Exception:
        return "<url inválida>"


def configurar_logging(settings: Settings, run_id: str) -> logging.Logger:
    logger = logging.getLogger(LOGGER_NAME)
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()
    logger.propagate = False
    logger.setLevel(settings.log_level)

    formatter = LineaFormatter(run_id)
    filtro = FiltroSecretos(settings.secretos())
    for handler in (DailyFileHandler(settings.log_dir), logging.StreamHandler(sys.stdout)):
        handler.setFormatter(formatter)
        handler.addFilter(filtro)
        logger.addHandler(handler)

    try:
        borrados = purgar_logs(settings.log_dir, settings.log_retencion_dias, date.today())
        log_evento(logger, logging.INFO, "logs.purga", f"Logs antiguos borrados: {borrados}",
                   retencion_dias=settings.log_retencion_dias)
    except OSError as exc:
        log_evento(logger, logging.WARNING, "logs.purga", f"No se pudieron borrar logs antiguos: {exc}")
    return logger


def _una_linea(texto: str) -> str:
    return texto.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ⏎ ")
