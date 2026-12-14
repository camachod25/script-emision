"""Registro de eventos con código estable y contexto clave=valor."""

from __future__ import annotations

import logging

LOGGER_NAME = "script_emision"


def log_evento(
    logger: logging.Logger,
    nivel: int,
    evento: str,
    mensaje: str,
    *,
    tipo: str | None = None,
    exc_info: bool = False,
    **ctx,
) -> None:
    contexto = {k: v for k, v in ctx.items() if v is not None}
    logger.log(nivel, mensaje, exc_info=exc_info, extra={"evento": evento, "tipo": tipo or "-", "ctx": contexto})
