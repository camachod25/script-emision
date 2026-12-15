import logging
from datetime import date

from app.application.eventos import log_evento
from app.infrastructure.config import Settings
from app.infrastructure.logging_setup import (
    DailyFileHandler,
    LineaFormatter,
    configurar_logging,
    enmascarar_url,
    purgar_logs,
)

BASE = {
    "ERP_DB_URL": "oracle+oracledb://u:secreta@h:1521/?service_name=X",
    "SQL_DIR": "/sql",
    "API_URL": "http://web:5000",
}


def _logger(nombre, handler):
    lg = logging.getLogger(nombre)
    lg.handlers.clear()
    lg.propagate = False
    lg.addHandler(handler)
    lg.setLevel(logging.INFO)
    return lg


def test_archivo_por_dia_y_cambio_de_fecha(tmp_path):
    dia = [date(2026, 12, 14)]
    h = DailyFileHandler(tmp_path, hoy=lambda: dia[0])
    h.setFormatter(LineaFormatter(run_id="abc"))
    lg = _logger("t1", h)
    log_evento(lg, logging.INFO, "emitir.inicio", "uno", tipo="facturas", ruc="1790011674001")
    dia[0] = date(2026, 12, 15)
    log_evento(lg, logging.WARNING, "emitir.fin", "dos")
    h.close()
    a = (tmp_path / "script-emision-2026-12-14.log").read_text(encoding="utf-8")
    assert "| INFO    | run=abc | facturas | emitir.inicio | ruc=1790011674001 | uno" in a
    b = (tmp_path / "script-emision-2026-12-15.log").read_text(encoding="utf-8")
    assert "| WARNING | run=abc | - | emitir.fin | - | dos" in b


def test_mensaje_multilinea_queda_en_una_linea(tmp_path):
    h = DailyFileHandler(tmp_path, hoy=lambda: date(2026, 12, 14))
    h.setFormatter(LineaFormatter(run_id="abc"))
    lg = _logger("t2", h)
    log_evento(lg, logging.WARNING, "x", "a\nb")
    h.close()
    lineas = (tmp_path / "script-emision-2026-12-14.log").read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 1 and lineas[0].endswith("a ⏎ b")


def test_traza_debajo_de_la_linea(tmp_path):
    h = DailyFileHandler(tmp_path, hoy=lambda: date(2026, 12, 14))
    h.setFormatter(LineaFormatter(run_id="abc"))
    lg = _logger("t3", h)
    try:
        raise ValueError("boom")
    except ValueError:
        log_evento(lg, logging.ERROR, "x", "fallo", exc_info=True)
    h.close()
    texto = (tmp_path / "script-emision-2026-12-14.log").read_text(encoding="utf-8")
    assert "| ERROR   |" in texto and "ValueError: boom" in texto


def test_purga_por_fecha_del_nombre(tmp_path):
    for n in ("script-emision-2026-11-01.log", "script-emision-2026-12-01.log", "otro-2020-01-01.log", "notas.txt"):
        (tmp_path / n).write_text("x")
    assert purgar_logs(tmp_path, 30, date(2026, 12, 14)) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "notas.txt", "otro-2020-01-01.log", "script-emision-2026-12-01.log",
    ]


def test_retencion_cero_no_borra(tmp_path):
    (tmp_path / "script-emision-2000-01-01.log").write_text("x")
    assert purgar_logs(tmp_path, 0, date(2026, 12, 14)) == 0
    assert (tmp_path / "script-emision-2000-01-01.log").exists()


def test_secretos_no_aparecen(tmp_path, capsys):
    s = Settings.from_env({**BASE, "LOG_DIR": str(tmp_path), "CLAVE_FIRMA_1790011674001": "k1"})
    lg = configurar_logging(s, "r1")
    log_evento(lg, logging.ERROR, "x", "fallo con k1 y secreta", url=s.erp_db_url)
    for h in lg.handlers:
        h.flush()
    salida = capsys.readouterr().out + "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.log"))
    assert "k1" not in salida and "secreta" not in salida and "***" in salida


def test_configurar_logging_purga_y_registra(tmp_path):
    (tmp_path / "script-emision-2000-01-01.log").write_text("x")
    s = Settings.from_env({**BASE, "LOG_DIR": str(tmp_path)})
    lg = configurar_logging(s, "r2")
    for h in lg.handlers:
        h.flush()
    assert not (tmp_path / "script-emision-2000-01-01.log").exists()
    assert "logs.purga" in "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.log"))


def test_enmascarar_url():
    assert "secreta" not in enmascarar_url("oracle+oracledb://u:secreta@h:1521/?service_name=X")


def test_secreto_corto_no_deforma_palabras(tmp_path, capsys):
    s = Settings.from_env({**BASE, "ERP_DB_URL": "oracle+oracledb://u:abc@h:1521/?service_name=X", "LOG_DIR": str(tmp_path)})
    lg = configurar_logging(s, "r3")
    log_evento(lg, logging.INFO, "x", "tabla abcdef y url u:abc@h")
    salida = capsys.readouterr().out
    assert "abcdef" in salida and "u:***@h" in salida


def test_secreto_url_encoded(tmp_path, capsys):
    s = Settings.from_env({**BASE, "ERP_DB_URL": "oracle+oracledb://u:p%40ss@h:1521/?service_name=X", "LOG_DIR": str(tmp_path)})
    lg = configurar_logging(s, "r4")
    log_evento(lg, logging.INFO, "x", "url cruda u:p%40ss@h y decodificada p@ss")
    salida = capsys.readouterr().out
    assert "p%40ss" not in salida and "p@ss" not in salida
