"""Configuración del script, solo desde variables de entorno."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

from sqlalchemy.engine import make_url

_PREFIJO_CLAVE = "CLAVE_FIRMA_"
_RUC = re.compile(r"^\d{13}$")


class ConfigError(Exception):
    """Configuración faltante o inválida."""


@dataclass(frozen=True)
class Settings:
    erp_db_url: str
    sql_dir: Path
    api_url: str
    claves_firma: dict[str, str]
    lote_maximo: int
    lote_emision: int
    poll_segundos: float
    poll_timeout_segundos: float
    http_timeout_segundos: float
    max_mensaje: int
    log_level: str
    log_dir: Path
    log_retencion_dias: int
    reenvio_minutos: int = 180

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        faltantes = [v for v in ("ERP_DB_URL", "SQL_DIR", "API_URL") if not (env.get(v) or "").strip()]
        if faltantes:
            raise ConfigError(f"Faltan variables de entorno obligatorias: {', '.join(faltantes)}")

        claves = {
            nombre[len(_PREFIJO_CLAVE):]: valor
            for nombre, valor in env.items()
            if nombre.startswith(_PREFIJO_CLAVE) and _RUC.match(nombre[len(_PREFIJO_CLAVE):]) and valor
        }
        log_level = (env.get("LOG_LEVEL") or "INFO").strip().upper()
        if log_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            raise ConfigError(f"LOG_LEVEL inválido: {log_level}")

        return cls(
            erp_db_url=env["ERP_DB_URL"].strip(),
            sql_dir=Path(env["SQL_DIR"].strip()),
            api_url=env["API_URL"].strip().rstrip("/"),
            claves_firma=claves,
            lote_maximo=_numero(env, "LOTE_MAXIMO", 500, int),
            lote_emision=_numero(env, "LOTE_EMISION", 50, int),
            poll_segundos=_numero(env, "POLL_SEGUNDOS", 10, float),
            poll_timeout_segundos=_numero(env, "POLL_TIMEOUT_SEGUNDOS", 900, float),
            http_timeout_segundos=_numero(env, "HTTP_TIMEOUT_SEGUNDOS", 60, float),
            max_mensaje=_numero(env, "MAX_MENSAJE", 4000, int),
            log_level=log_level,
            log_dir=Path((env.get("LOG_DIR") or "/app/logs").strip()),
            log_retencion_dias=_numero(env, "LOG_RETENCION_DIAS", 30, int, minimo=0),
            reenvio_minutos=_numero(env, "REENVIO_MINUTOS", 180, int),
        )

    def secretos(self) -> list[str]:
        """Valores que nunca deben aparecer en los logs."""
        valores = list(self.claves_firma.values())
        try:
            valores.append(make_url(self.erp_db_url).password or "")
        except Exception:
            pass
        return [v for v in valores if v]


def _numero(env: Mapping[str, str], nombre: str, defecto, tipo: Callable, minimo: float = 1):
    crudo = (env.get(nombre) or "").strip()
    if not crudo:
        return defecto
    try:
        valor = tipo(crudo)
    except ValueError:
        raise ConfigError(f"{nombre} debe ser numérico: {crudo!r}") from None
    if valor < minimo:
        raise ConfigError(f"{nombre} debe ser >= {minimo}: {crudo!r}")
    return valor
