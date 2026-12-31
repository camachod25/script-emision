"""ERP de prueba en SQLite que cumple el perfil tests/sql_sqlite."""

from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

PERFIL = Path(__file__).parent / "sql_sqlite"
PERFIL_NOTAS = Path(__file__).parent / "sql_sqlite_notas"
RUC = "1790011674001"

ESQUEMA = [
    """CREATE TABLE cab (
        FCA_ID INTEGER PRIMARY KEY, RUC_EMISOR TEXT, AMBIENTE TEXT, ESTAB TEXT, PTO_EMI TEXT, SECUENCIAL INTEGER,
        FECHA_EMISION TEXT, TIPO_ID TEXT, CLI_ID TEXT, CLI_RAZON TEXT, CLI_CORREO TEXT, FORMA_PAGO TEXT,
        SUBTOTAL NUMERIC, IMPUESTO NUMERIC, TOTAL NUMERIC, OBSERVACION TEXT, ESTADO TEXT, ESTADO_ELECTRONICO TEXT,
        MENSAJE TEXT, CLAVE_ACCESO TEXT, FECHA_AUTORIZACION TEXT, FECHA_RESPUESTA TEXT, FECHA_ULTIMO_ENVIO TEXT)""",
    """CREATE TABLE det (
        FCA_ID INTEGER, LINEA INTEGER, CODIGO TEXT, NOMBRE TEXT, CANTIDAD NUMERIC, PRECIO NUMERIC,
        DESCUENTO NUMERIC, SUBTOTAL NUMERIC, COD_IMP TEXT, COD_PORC TEXT, TARIFA NUMERIC, IMPUESTO NUMERIC)""",
    """CREATE TABLE nc_cab (
        NCC_ID INTEGER PRIMARY KEY, FCA_ID_ORIGEN INTEGER, RUC_EMISOR TEXT, AMBIENTE TEXT, ESTAB TEXT, PTO_EMI TEXT,
        SECUENCIAL INTEGER, FECHA_EMISION TEXT, NUM_DOC_MOD TEXT, FECHA_DOC_MOD TEXT, MOTIVO TEXT,
        TIPO_ID TEXT, CLI_ID TEXT, CLI_RAZON TEXT, CLI_CORREO TEXT,
        SUBTOTAL NUMERIC, IMPUESTO NUMERIC, TOTAL NUMERIC, OBSERVACION TEXT, ESTADO TEXT, ESTADO_ELECTRONICO TEXT,
        MENSAJE TEXT, CLAVE_ACCESO TEXT, FECHA_AUTORIZACION TEXT, FECHA_RESPUESTA TEXT, FECHA_ULTIMO_ENVIO TEXT)""",
    """CREATE TABLE nc_det (
        NCC_ID INTEGER, LINEA INTEGER, CODIGO TEXT, NOMBRE TEXT, CANTIDAD NUMERIC, PRECIO NUMERIC,
        DESCUENTO NUMERIC, SUBTOTAL NUMERIC, COD_IMP TEXT, COD_PORC TEXT, TARIFA NUMERIC, IMPUESTO NUMERIC)""",
]


def crear_engine(url: str = "sqlite://"):
    return create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})


def crear_erp(engine=None, facturas=((1, "PENDIENTE"), (2, "PENDIENTE"), (3, "AUTORIZADO")), ruc=RUC):
    engine = engine or crear_engine()
    with engine.begin() as cx:
        for sentencia in ESQUEMA:
            cx.execute(text(sentencia))
        for pk, estado in facturas:
            insertar_factura(cx, pk, estado, ruc=ruc)
    return engine


def insertar_factura(cx, pk, estado="PENDIENTE", ruc=RUC, observacion="Gracias"):
    cx.execute(text(
        "INSERT INTO cab VALUES (:pk, :ruc, '1', '001', '002', :pk, '2026-12-14', '05', '0102030405', 'María',"
        " 'm@x.ec', '01', 10, 1.5, 11.5, :obs, 'GENERADA', :estado, NULL, NULL, NULL, NULL, NULL)"
    ), {"pk": pk, "ruc": ruc, "estado": estado, "obs": observacion})
    cx.execute(text(
        "INSERT INTO det VALUES (:pk, 1, 'P1', 'Producto', 1, 10, 0, 10, '2', '4', 15, 1.5)"
    ), {"pk": pk})


def insertar_nota(cx, pk, factura, estado="PENDIENTE"):
    cx.execute(text(
        "INSERT INTO nc_cab VALUES (:pk, :factura, :ruc, '1', '001', '002', :pk, '2026-12-14', '001-002-000000003',"
        " '2026-12-14', 'Devolución', '05', '0102030405', 'María', 'm@x.ec', 10, 1.5, 11.5, 'Gracias', 'GENERADA',"
        " :estado, NULL, NULL, NULL, NULL, NULL)"
    ), {"pk": pk, "factura": factura, "ruc": RUC, "estado": estado})
    cx.execute(text(
        "INSERT INTO nc_det VALUES (:pk, 1, 'P1', 'Producto', 1, 10, 0, 10, '2', '4', 15, 1.5)"
    ), {"pk": pk})


def clave(pk, ruc=RUC, estab="001", pto="002"):
    """Clave de acceso de 49 dígitos con la estructura del SRI (fecha, tipo, ruc, ambiente, serie, secuencial...)."""
    return f"14122026" + "01" + ruc + "1" + estab + pto + f"{int(pk):09d}" + "12345678" + "1" + "7"


def fila(engine, pk):
    with engine.connect() as cx:
        return dict(cx.execute(text("SELECT * FROM cab WHERE FCA_ID = :pk"), {"pk": pk}).mappings().one())


def fila_nota(engine, pk):
    with engine.connect() as cx:
        return dict(cx.execute(text("SELECT * FROM nc_cab WHERE NCC_ID = :pk"), {"pk": pk}).mappings().one())
