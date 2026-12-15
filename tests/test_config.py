from pathlib import Path

import pytest

from app.infrastructure.config import ConfigError, Settings

BASE = {
    "ERP_DB_URL": "oracle+oracledb://u:secreta@h:1521/?service_name=X",
    "SQL_DIR": "/sql",
    "API_URL": "http://web:5000/",
}


def test_defaults():
    s = Settings.from_env(BASE)
    assert (s.lote_maximo, s.lote_emision, s.poll_segundos, s.poll_timeout_segundos) == (500, 50, 10, 900)
    assert (s.http_timeout_segundos, s.max_mensaje, s.log_level, s.log_retencion_dias) == (60, 4000, "INFO", 30)
    assert s.log_dir == Path("/app/logs") and s.api_url == "http://web:5000"
    assert s.sql_dir == Path("/sql")


def test_claves_firma_por_ruc():
    s = Settings.from_env({**BASE, "CLAVE_FIRMA_1790011674001": "k1", "CLAVE_FIRMA_123": "x", "OTRA": "y"})
    assert s.claves_firma == {"1790011674001": "k1"}


def test_faltan_obligatorias():
    with pytest.raises(ConfigError, match="ERP_DB_URL"):
        Settings.from_env({"SQL_DIR": "/sql", "API_URL": "http://x"})


def test_numero_invalido():
    with pytest.raises(ConfigError, match="LOTE_EMISION"):
        Settings.from_env({**BASE, "LOTE_EMISION": "abc"})


def test_secretos():
    s = Settings.from_env({**BASE, "CLAVE_FIRMA_1790011674001": "k1"})
    assert set(s.secretos()) == {"k1", "secreta"}


def test_reenvio_minutos():
    assert Settings.from_env(BASE).reenvio_minutos == 180
    assert Settings.from_env({**BASE, "REENVIO_MINUTOS": "60"}).reenvio_minutos == 60
