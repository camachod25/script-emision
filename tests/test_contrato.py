import shutil

import pytest

from app.infrastructure.sql.cargador import CargadorSql
from app.infrastructure.sql.contrato import parametros_de, validar_contrato
from app.domain.tipos import TIPOS
from tests.sql_fixtures import PERFIL, crear_erp


@pytest.fixture
def perfil(tmp_path):
    destino = tmp_path / "perfil"
    shutil.copytree(PERFIL, destino)
    return destino


def _archivo(perfil, nombre):
    return perfil / "facturas" / f"{nombre}.sql"


def test_contrato_valido():
    r = validar_contrato(crear_erp(), CargadorSql(PERFIL))
    assert r.errores == [] and r.advertencias == []


def test_falta_columna(perfil):
    a = _archivo(perfil, "pendientes")
    a.write_text(a.read_text().replace("AS secuencial", "AS sec"))
    r = validar_contrato(crear_erp(), CargadorSql(perfil))
    assert any("pendientes.sql" in e and "secuencial" in e for e in r.errores)


def test_falta_archivo(perfil):
    _archivo(perfil, "pagos").unlink()
    r = validar_contrato(crear_erp(), CargadorSql(perfil))
    assert any("pagos.sql" in e for e in r.errores)


def test_parametro_desconocido(perfil):
    a = _archivo(perfil, "actualizar_estado")
    a.write_text(a.read_text().replace(":mensaje", ":otro"))
    r = validar_contrato(crear_erp(), CargadorSql(perfil))
    assert any("actualizar_estado.sql" in e and "otro" in e for e in r.errores)


def test_reclamar_sin_pk(perfil):
    _archivo(perfil, "reclamar").write_text("UPDATE cab SET ESTADO_ELECTRONICO = 'EN_PROCESO'")
    r = validar_contrato(crear_erp(), CargadorSql(perfil))
    assert any("reclamar.sql" in e and "pk_cliente" in e for e in r.errores)


def test_columna_sobrante_es_advertencia(perfil):
    a = _archivo(perfil, "pendientes")
    a.write_text(a.read_text().replace("FROM cab", ", 'x' AS sobrante FROM cab", 1))
    r = validar_contrato(crear_erp(), CargadorSql(perfil))
    assert r.errores == [] and any("sobrante" in w for w in r.advertencias)


def test_consulta_con_error_sql(perfil):
    _archivo(perfil, "rucs_en_curso").write_text("SELECT x AS ruc FROM no_existe")
    r = validar_contrato(crear_erp(), CargadorSql(perfil))
    assert any("rucs_en_curso.sql" in e and "no_existe" in e for e in r.errores)


def test_sin_tipos_activos(tmp_path):
    r = validar_contrato(crear_erp(), CargadorSql(tmp_path))
    assert r.errores


def test_parametros_ignoran_literales():
    sql = "UPDATE t SET f = TO_DATE('10:20:30','HH24:MI:SS') WHERE id = :pk_cliente AND x::int = 1"
    assert parametros_de(sql) == {"pk_cliente"}


def test_punto_y_coma_final():
    assert not CargadorSql(PERFIL).sentencia(TIPOS["facturas"], "rucs_en_curso").endswith(";")


def test_parametro_dentro_de_literal_se_detecta(perfil):
    # SQLAlchemy toma ' :x' dentro de un literal como parámetro: fallaría en cada ejecución
    a = _archivo(perfil, "actualizar_estado")
    a.write_text(a.read_text().replace("MENSAJE = :mensaje", "MENSAJE = 'Ref: :x'"))
    r = validar_contrato(crear_erp(), CargadorSql(perfil))
    assert any("actualizar_estado.sql" in e and "'x'" in e for e in r.errores)


def test_pk_solo_en_comentario_no_cuenta(perfil):
    _archivo(perfil, "reclamar").write_text(
        "UPDATE cab SET ESTADO_ELECTRONICO = 'EN_PROCESO', FECHA_ULTIMO_ENVIO = :fecha_proceso\n-- WHERE FCA_ID = :pk_cliente")
    r = validar_contrato(crear_erp(), CargadorSql(perfil))
    assert any("reclamar.sql" in e and "pk_cliente" in e for e in r.errores)


def test_comentario_al_final_de_la_consulta(perfil):
    a = _archivo(perfil, "pagos")
    a.write_text(a.read_text() + "\n-- un solo pago por factura")
    assert validar_contrato(crear_erp(), CargadorSql(perfil)).errores == []
