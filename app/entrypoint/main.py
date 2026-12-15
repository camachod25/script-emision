"""CLI del script: emitir | consolidar | procesar | validar-sql. Composition root."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
import uuid
from datetime import datetime
from typing import Callable, Mapping

from sqlalchemy import create_engine

from app.application.consolidar import ConsolidarEmitidos
from app.application.emitir import EmitirPendientes
from app.application.eventos import log_evento
from app.infrastructure.api.http_api import HttpApiEmision
from app.infrastructure.config import ConfigError, Settings
from app.infrastructure.logging_setup import configurar_logging, enmascarar_url
from app.infrastructure.sql.cargador import CargadorSql
from app.infrastructure.sql.contrato import validar_contrato
from app.infrastructure.sql.fuente_sql import SqlFuenteDocumentos

COMANDOS = ("emitir", "consolidar", "procesar", "validar-sql")

SALIDA_OK = 0
SALIDA_API_CAIDA = 1
SALIDA_FATAL = 2


def _argumentos(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="script-emision",
        description="Emite los documentos pendientes del ERP con la API de emisión y consolida el resultado.",
    )
    parser.add_argument("comando", choices=COMANDOS)
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    env: Mapping[str, str] | None = None,
    engine_factory: Callable = create_engine,
    api_factory: Callable = HttpApiEmision,
) -> int:
    args = _argumentos(argv)
    env = os.environ if env is None else env
    run_id = uuid.uuid4().hex[:6]
    inicio = time.monotonic()

    try:
        settings = Settings.from_env(env)
    except ConfigError as exc:
        fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"{fecha} | CRITICAL | run={run_id} | - | config.error | - | {exc}", file=sys.stderr)
        return SALIDA_FATAL

    logger = configurar_logging(settings, run_id)
    log_evento(logger, logging.INFO, "run.inicio", f"Inicia '{args.comando}'",
               bd=enmascarar_url(settings.erp_db_url), sql_dir=str(settings.sql_dir), api=settings.api_url)

    codigo = SALIDA_FATAL
    engine = None
    try:
        codigo, engine = _ejecutar(args.comando, settings, logger, run_id, engine_factory, api_factory)
    except Exception as exc:
        log_evento(logger, logging.CRITICAL, "run.error", f"Error no controlado: {exc}", exc_info=True)
        codigo = SALIDA_FATAL
    finally:
        if engine is not None:
            engine.dispose()
        log_evento(logger, logging.INFO, "run.fin", f"Termina '{args.comando}' con código {codigo}",
                   duracion_s=round(time.monotonic() - inicio, 1))
        for handler in logger.handlers:
            handler.flush()
    return codigo


def _ejecutar(comando, settings, logger, run_id, engine_factory, api_factory):
    try:
        engine = engine_factory(settings.erp_db_url)
    except Exception as exc:
        log_evento(logger, logging.CRITICAL, "bd.error", f"No se pudo crear la conexión al ERP: {exc}")
        return SALIDA_FATAL, None

    cargador = CargadorSql(settings.sql_dir)
    validacion = validar_contrato(engine, cargador)
    for advertencia in validacion.advertencias:
        log_evento(logger, logging.WARNING, "sql.advertencia", advertencia)
    if validacion.errores:
        for error in validacion.errores:
            log_evento(logger, logging.CRITICAL, "sql.contrato", error)
        return SALIDA_FATAL, engine
    log_evento(logger, logging.INFO, "sql.contrato", "Los SQL cumplen el contrato",
               tipos=",".join(t.url for t in cargador.tipos_activos()))

    api = api_factory(
        settings.api_url, run_id, logger,
        timeout=settings.http_timeout_segundos,
        poll_segundos=settings.poll_segundos,
        poll_timeout=settings.poll_timeout_segundos,
    )
    if comando == "validar-sql":
        return SALIDA_OK, engine

    fuente = SqlFuenteDocumentos(engine, cargador)
    emitir = EmitirPendientes(
        fuente, api, settings.claves_firma, lote_maximo=settings.lote_maximo, lote_emision=settings.lote_emision,
        max_mensaje=settings.max_mensaje, reloj=datetime.now, logger=logger,
    )
    consolidar = ConsolidarEmitidos(fuente, api, max_mensaje=settings.max_mensaje, reloj=datetime.now, logger=logger,
                                    reenvio_minutos=settings.reenvio_minutos)

    for tipo in fuente.tipos_activos():
        rucs_extra: set[str] = set()
        rucs_en_vuelo: set[str] = set()
        if comando in ("emitir", "procesar"):
            resumen = emitir.ejecutar(tipo)
            rucs_extra, rucs_en_vuelo = resumen.rucs_tocados, resumen.rucs_en_vuelo
        if comando in ("consolidar", "procesar"):
            consolidar.ejecutar(tipo, rucs_extra=rucs_extra, rucs_en_vuelo=rucs_en_vuelo)

    if getattr(api, "llamadas_fallidas", 0) > 0 and getattr(api, "llamadas_ok", 0) == 0:
        log_evento(logger, logging.ERROR, "api.caida", "Ninguna llamada a la API tuvo éxito en esta ejecución")
        return SALIDA_API_CAIDA, engine
    return SALIDA_OK, engine


if __name__ == "__main__":
    sys.exit(main())
