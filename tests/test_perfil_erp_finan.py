import re
from pathlib import Path

import pytest

from app.domain.tipos import TIPOS
from app.infrastructure.sql.cargador import CargadorSql
from app.infrastructure.sql.contrato import ESCRITURAS, consultas_de, obligatorios_de, parametros_de, sin_comentarios

PERFIL = CargadorSql(Path(__file__).parent.parent / "sql" / "erp_finan_oracle")
FACT = TIPOS["facturas"]
NC = TIPOS["notas-credito"]


ambos_tipos = pytest.mark.parametrize("tipo", [FACT, NC], ids=lambda t: t.url)


@ambos_tipos
def test_archivos_y_sin_punto_y_coma(tipo):
    for nombre in obligatorios_de(tipo) | {"info_adicional"}:
        sql = PERFIL.sentencia(tipo, nombre)
        assert sql and not sql.endswith(";"), nombre


@ambos_tipos
def test_alias_de_columnas_obligatorias(tipo):
    for nombre, columnas in consultas_de(tipo).items():
        texto = PERFIL.sentencia(tipo, nombre).lower()
        for c in columnas:
            assert re.search(rf"\bas\s+{c}\b", texto), (nombre, c)


@ambos_tipos
def test_parametros_permitidos(tipo):
    for nombre, permitidos in ESCRITURAS.items():
        usados = parametros_de(PERFIL.sentencia(tipo, nombre))
        assert "pk_cliente" in usados and usados <= permitidos, nombre


@ambos_tipos
def test_listas_usan_pks(tipo):
    for nombre in {"detalles", "pagos", "info_adicional"} & consultas_de(tipo).keys():
        assert parametros_de(PERFIL.sentencia(tipo, nombre)) == {"pks"}, nombre


def test_reclamar_solo_si_sigue_pendiente():
    sql = PERFIL.sentencia(FACT, "reclamar")
    assert "FCA_ESTADO_ELECTRONICO = 'PENDIENTE'" in sql and "FCA_ESTADO = 'GENERADA'" in sql


def test_fecha_autorizacion_casteada_a_date():
    # Oracle: COALESCE(<bind NULL sin tipo>, <columna DATE>) da ORA-00932
    assert "CAST(:fecha_autorizacion AS DATE)" in PERFIL.sentencia(FACT, "actualizar_estado")


def test_actualizar_estado_solo_documentos_propios():
    sql = PERFIL.sentencia(FACT, "actualizar_estado")
    assert "SUBSTR(:clave_acceso, 25, 15)" in sql and "SUBSTR(:clave_acceso, 11, 13)" in sql
    assert "FCA_ESTADO_ELECTRONICO IN ('EN_PROCESO', 'RECIBIDA', 'DEVUELTA')" in sql


def test_vuelta_a_pendiente_por_antiguedad():
    sql = PERFIL.sentencia(FACT, "actualizar_estado")
    assert "FCA_FECHA_ULTIMO_ENVIO < CAST(:reclamado_antes_de AS DATE)" in sql


def test_notas_credito_pendientes():
    sql = PERFIL.sentencia(NC, "pendientes")
    assert "f.FCA_ID = c.FCA_ID_ORIGEN" in sql and "f.FCA_ESTADO_ELECTRONICO = 'AUTORIZADO'" in sql
    assert "c.NCC_ESTADO = 'GENERADA'" in sql and "c.NCC_ESTADO_ELECTRONICO = 'PENDIENTE'" in sql
    assert "SUBSTR(c.NCC_DIRECCION_COMPRADOR, 1, 300)" in sql and "propina" not in sin_comentarios(sql).lower()


def test_notas_credito_escrituras():
    reclamar, sql = PERFIL.sentencia(NC, "reclamar"), PERFIL.sentencia(NC, "actualizar_estado")
    assert "NCC_ESTADO_ELECTRONICO = 'PENDIENTE'" in reclamar and "NCC_ESTADO = 'GENERADA'" in reclamar
    assert "CAST(:fecha_autorizacion AS DATE)" in sql
    assert "NCC_FECHA_ULTIMO_ENVIO < CAST(:reclamado_antes_de AS DATE)" in sql
    assert "SUBSTR(:clave_acceso, 11, 13)" in sql and "SUBSTR(:clave_acceso, 25, 15)" in sql
    assert "NCC_ESTADO_ELECTRONICO IN ('EN_PROCESO', 'RECIBIDA', 'DEVUELTA')" in sql
    assert "FCA_" not in sql and "FCA_" not in reclamar


def test_notas_credito_observacion_recortada_al_limite_de_la_api():
    assert "SUBSTR(c.NCC_OBSERVACION, 1, 300)" in PERFIL.sentencia(NC, "info_adicional")


def test_facturas_textos_recortados_al_limite_de_la_api():
    assert "SUBSTR(c.CLI_DIRECCION, 1, 300)" in PERFIL.sentencia(FACT, "pendientes")
    assert "SUBSTR(c.FCA_OBSERVACION, 1, 300)" in PERFIL.sentencia(FACT, "info_adicional")
