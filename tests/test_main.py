import shutil

import pytest

from app.application.ports import ApiError, DocumentoEmitido
from app.entrypoint.main import main
from tests.fakes import FakeApi
from tests.sql_fixtures import PERFIL, RUC, clave, crear_engine, crear_erp, fila


@pytest.fixture
def engine(tmp_path):
    # SQLite en archivo: main() hace engine.dispose() y una base en memoria se perdería
    return crear_erp(crear_engine(f"sqlite:///{tmp_path / 'erp.db'}"), facturas=((1, "PENDIENTE"),))


def entorno(tmp_path, perfil=PERFIL, **extra):
    return {
        "ERP_DB_URL": "sqlite://", "SQL_DIR": str(perfil), "API_URL": "http://api",
        "LOG_DIR": str(tmp_path / "logs"), f"CLAVE_FIRMA_{RUC}": "k1", **extra,
    }


def correr(argv, env, engine, api):
    creados = {}

    def api_factory(*args, **kwargs):
        creados["args"] = (args, kwargs)
        return api

    return main(argv, env=env, engine_factory=lambda url: engine, api_factory=api_factory), creados


def test_procesar_end_to_end(tmp_path, engine):
    api = FakeApi()
    api.emitidas[RUC] = [DocumentoEmitido(clave(1), "1", "AUTORIZADO")]
    codigo, _ = correr(["procesar"], entorno(tmp_path), engine, api)
    f = fila(engine, 1)
    assert codigo == 0
    assert (f["ESTADO_ELECTRONICO"], f["CLAVE_ACCESO"]) == ("AUTORIZADO", clave(1))
    assert api.emitidos == [(RUC, "k1", ["1"])] and api.consolidados == [(RUC, clave(1))]
    logs = list((tmp_path / "logs").glob("script-emision-*.log"))
    assert len(logs) == 1 and "run.fin" in logs[0].read_text(encoding="utf-8")


def test_emitir_solo_no_consolida(tmp_path, engine):
    api = FakeApi()
    api.emitidas[RUC] = [DocumentoEmitido("CA1", "1", "AUTORIZADO")]
    codigo, _ = correr(["emitir"], entorno(tmp_path), engine, api)
    assert codigo == 0 and fila(engine, 1)["ESTADO_ELECTRONICO"] == "EN_PROCESO" and api.consolidados == []


def test_consolidar_solo(tmp_path, engine):
    with engine.begin() as cx:
        cx.exec_driver_sql("UPDATE cab SET ESTADO_ELECTRONICO = 'EN_PROCESO'")
    api = FakeApi()
    api.emitidas[RUC] = [DocumentoEmitido(clave(1), "1", "NO AUTORIZADO")]
    codigo, _ = correr(["consolidar"], entorno(tmp_path), engine, api)
    assert codigo == 0 and fila(engine, 1)["ESTADO_ELECTRONICO"] == "NO AUTORIZADO" and api.recibidos == []


def test_validar_sql_ok(tmp_path, engine):
    api = FakeApi()
    codigo, _ = correr(["validar-sql"], entorno(tmp_path), engine, api)
    assert codigo == 0 and api.recibidos == [] and api.emitidas == {}


def test_contrato_invalido_sale_2(tmp_path, engine):
    perfil = tmp_path / "perfil"
    shutil.copytree(PERFIL, perfil)
    (perfil / "facturas" / "pagos.sql").unlink()
    codigo, _ = correr(["procesar"], entorno(tmp_path, perfil), engine, FakeApi())
    texto = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "logs").glob("*.log"))
    assert codigo == 2 and "| CRITICAL |" in texto and "pagos.sql" in texto


def test_config_invalida_sale_2(capsys, engine):
    codigo = main(["procesar"], env={"SQL_DIR": "/x", "API_URL": "http://x"}, engine_factory=lambda url: engine)
    assert codigo == 2 and "ERP_DB_URL" in capsys.readouterr().err


def test_bd_inaccesible_sale_2(tmp_path):
    def falla(url):
        raise RuntimeError("no se pudo cargar el driver")
    codigo = main(["procesar"], env=entorno(tmp_path), engine_factory=falla, api_factory=lambda *a, **k: FakeApi())
    assert codigo == 2


def test_api_caida_sale_1(tmp_path, engine):
    api = FakeApi()
    api.falla_recibir = ApiError("sin conexión")
    api.falla_consultar = {RUC}
    api.llamadas_ok, api.llamadas_fallidas = 0, 2
    codigo, _ = correr(["procesar"], entorno(tmp_path), engine, api)
    assert codigo == 1 and fila(engine, 1)["ESTADO_ELECTRONICO"] == "PENDIENTE"


def test_errores_de_documentos_salen_0(tmp_path, engine):
    api = FakeApi()
    api.rechazos["1"] = "tarifa inválida"
    codigo, _ = correr(["procesar"], entorno(tmp_path), engine, api)
    assert codigo == 0 and fila(engine, 1)["ESTADO_ELECTRONICO"] == "ERROR_ENVIO"


def test_api_factory_recibe_configuracion(tmp_path, engine):
    _, creados = correr(["validar-sql"], entorno(tmp_path, POLL_SEGUNDOS="3"), engine, FakeApi())
    args, kwargs = creados["args"]
    assert args[0] == "http://api" and kwargs["poll_segundos"] == 3
