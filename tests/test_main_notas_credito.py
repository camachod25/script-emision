import pytest

from app.application.ports import DocumentoEmitido
from tests.fakes import FakeApi
from tests.sql_fixtures import PERFIL_NOTAS, RUC, clave, crear_engine, crear_erp, fila, fila_nota, insertar_nota
from tests.test_main import correr, entorno


@pytest.fixture
def engine(tmp_path):
    e = crear_erp(crear_engine(f"sqlite:///{tmp_path / 'erp.db'}"), facturas=((1, "AUTORIZADO"), (2, "PENDIENTE")))
    with e.begin() as cx:
        insertar_nota(cx, 1, factura=1)
        insertar_nota(cx, 2, factura=2)
    return e


def test_procesar_nota(tmp_path, engine):
    api = FakeApi()
    api.emitidas[RUC] = [DocumentoEmitido(clave(1), "1", "AUTORIZADO")]
    antes = fila(engine, 1)
    codigo, _ = correr(["procesar"], entorno(tmp_path, PERFIL_NOTAS), engine, api)
    assert codigo == 0 and api.emitidos == [(RUC, "k1", ["1"])]
    assert fila_nota(engine, 1)["ESTADO_ELECTRONICO"] == "AUTORIZADO"
    assert api.consolidados == [(RUC, clave(1))]
    assert fila(engine, 1) == antes  # misma pk: la factura no se toca
    assert fila_nota(engine, 2)["ESTADO_ELECTRONICO"] == "PENDIENTE"  # factura de origen sin autorizar
    assert fila_nota(engine, 2)["FECHA_ULTIMO_ENVIO"] is None


def test_clave_de_otra_serie_no_se_escribe(tmp_path, engine):
    api = FakeApi()
    api.emitidas[RUC] = [DocumentoEmitido(clave(1, pto="009"), "1", "AUTORIZADO")]
    correr(["procesar"], entorno(tmp_path, PERFIL_NOTAS), engine, api)
    assert fila_nota(engine, 1)["ESTADO_ELECTRONICO"] == "EN_PROCESO" and api.consolidados == []
