import re
from pathlib import Path

from app.domain.tipos import TIPOS
from app.infrastructure.sql.cargador import CargadorSql
from app.infrastructure.sql.contrato import CONSULTAS, ESCRITURAS, OBLIGATORIOS, parametros_de

PERFIL = CargadorSql(Path(__file__).parent.parent / "sql" / "erp_finan_oracle")
FACT = TIPOS["facturas"]


def test_archivos_y_sin_punto_y_coma():
    for nombre in OBLIGATORIOS | {"info_adicional"}:
        sql = PERFIL.sentencia(FACT, nombre)
        assert sql and not sql.endswith(";"), nombre


def test_alias_de_columnas_obligatorias():
    for nombre, columnas in CONSULTAS.items():
        texto = PERFIL.sentencia(FACT, nombre).lower()
        for c in columnas:
            assert re.search(rf"\bas\s+{c}\b", texto), (nombre, c)


def test_parametros_permitidos():
    for nombre, permitidos in ESCRITURAS.items():
        usados = parametros_de(PERFIL.sentencia(FACT, nombre))
        assert "pk_cliente" in usados and usados <= permitidos, nombre


def test_listas_usan_pks():
    for nombre in ("detalles", "pagos", "info_adicional"):
        assert parametros_de(PERFIL.sentencia(FACT, nombre)) == {"pks"}, nombre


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
