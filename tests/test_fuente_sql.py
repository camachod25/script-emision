import shutil
from datetime import datetime, timedelta

import pytest

from app.domain.estados import CambioEstado
from app.domain.tipos import TIPOS
from app.infrastructure.sql import fuente_sql
from app.infrastructure.sql.cargador import CargadorSql
from app.infrastructure.sql.fuente_sql import SqlFuenteDocumentos
from tests.sql_fixtures import PERFIL, RUC, clave, crear_erp, fila

FACT = TIPOS["facturas"]
AHORA = datetime(2026, 12, 14, 3, 0, 0)


@pytest.fixture
def engine():
    return crear_erp()


@pytest.fixture
def fuente(engine):
    return SqlFuenteDocumentos(engine, CargadorSql(PERFIL))


def test_tipos_activos(fuente):
    assert [t.url for t in fuente.tipos_activos()] == ["facturas"]


def test_pendientes_minusculas_y_limite(fuente):
    filas = fuente.pendientes(FACT, limite=1)
    assert len(filas) == 1 and filas[0]["pk_cliente"] == 1 and filas[0]["secuencial"] == "000000001"
    assert len(fuente.pendientes(FACT, limite=10)) == 2


def test_detalles_por_lotes(fuente, monkeypatch):
    monkeypatch.setattr(fuente_sql, "TAMANO_LOTE_IN", 1)
    assert {r["pk_cliente"] for r in fuente.detalles(FACT, ["1", "2"])} == {1, 2}


def test_listas_vacias_sin_pks(fuente):
    assert fuente.detalles(FACT, []) == [] and fuente.pagos(FACT, []) == []


def test_pagos_e_info(fuente):
    assert fuente.pagos(FACT, ["1"])[0]["forma_pago"] == "01"
    assert fuente.info_adicional(FACT, ["1"])[0]["valor"] == "Gracias"


def test_reclamar_una_sola_vez(fuente, engine):
    assert fuente.reclamar(FACT, "1", AHORA) is True
    assert fuente.reclamar(FACT, "1", AHORA) is False
    assert fila(engine, 1)["ESTADO_ELECTRONICO"] == "EN_PROCESO"


def test_actualizar_estado_no_pisa_clave(fuente, engine):
    fuente.reclamar(FACT, "1", AHORA)
    assert fuente.actualizar_estado(FACT, CambioEstado("1", "RECIBIDA", AHORA, clave_acceso=clave(1))) == 1
    assert fuente.actualizar_estado(FACT, CambioEstado("1", "AUTORIZADO", AHORA, mensaje="ok")) == 1
    f = fila(engine, 1)
    assert (f["ESTADO_ELECTRONICO"], f["CLAVE_ACCESO"], f["MENSAJE"]) == ("AUTORIZADO", clave(1), "ok")
    assert fuente.actualizar_estado(FACT, CambioEstado("999", "AUTORIZADO", AHORA)) == 0


def test_rucs_en_curso(fuente):
    assert fuente.rucs_en_curso(FACT) == []
    fuente.reclamar(FACT, "1", AHORA)
    assert fuente.rucs_en_curso(FACT) == [RUC]


def test_info_adicional_opcional(tmp_path, engine):
    shutil.copytree(PERFIL, tmp_path / "perfil")
    (tmp_path / "perfil" / "facturas" / "info_adicional.sql").unlink()
    fuente = SqlFuenteDocumentos(engine, CargadorSql(tmp_path / "perfil"))
    assert fuente.info_adicional(FACT, ["1"]) == []


def test_carpetas_que_no_son_tipos_se_ignoran(tmp_path):
    (tmp_path / "facturas").mkdir()
    (tmp_path / "otra").mkdir()
    assert [t.url for t in CargadorSql(tmp_path).tipos_activos()] == ["facturas"]


def test_clave_de_otro_documento_no_se_escribe(fuente, engine):
    fuente.reclamar(FACT, "1", AHORA)
    assert fuente.actualizar_estado(FACT, CambioEstado("1", "AUTORIZADO", AHORA, clave_acceso=clave(99))) == 0
    assert fuente.actualizar_estado(FACT, CambioEstado("1", "AUTORIZADO", AHORA, clave_acceso=clave(1, ruc="0990011674001"))) == 0
    assert fila(engine, 1)["ESTADO_ELECTRONICO"] == "EN_PROCESO"


def test_documento_resuelto_no_vuelve_a_pendiente(fuente, engine):
    # FCA_ID 3 ya está AUTORIZADO en el ERP: ni otro estado ni una vuelta a PENDIENTE lo tocan
    assert fuente.actualizar_estado(FACT, CambioEstado("3", "PENDIENTE", AHORA, clave_acceso=clave(3))) == 0
    assert fuente.actualizar_estado(FACT, CambioEstado("3", "ERROR_ENVIO", AHORA)) == 0
    assert fila(engine, 3)["ESTADO_ELECTRONICO"] == "AUTORIZADO"


def test_reescritura_idempotente_del_estado_final(fuente, engine):
    fuente.reclamar(FACT, "1", AHORA)
    cambio = CambioEstado("1", "AUTORIZADO", AHORA, clave_acceso=clave(1))
    assert fuente.actualizar_estado(FACT, cambio) == 1
    assert fuente.actualizar_estado(FACT, cambio) == 1   # consolidar falló la vez anterior: se repite


def test_vuelta_a_pendiente_respeta_antiguedad_del_reclamo(fuente, engine):
    fuente.reclamar(FACT, "1", AHORA)
    reciente = CambioEstado("1", "PENDIENTE", AHORA, clave_acceso=clave(1), reclamado_antes_de=AHORA - timedelta(hours=1))
    assert fuente.actualizar_estado(FACT, reciente) == 0       # otra ejecución puede tener la tarea en cola
    vieja = CambioEstado("1", "PENDIENTE", AHORA, clave_acceso=clave(1), reclamado_antes_de=AHORA + timedelta(minutes=1))
    assert fuente.actualizar_estado(FACT, vieja) == 1
