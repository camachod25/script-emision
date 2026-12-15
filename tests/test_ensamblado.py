from datetime import date
from decimal import Decimal

from app.domain.ensamblado import armar_documentos, clave_pk, normalizar_valor
from app.domain.tipos import TIPOS
from tests.dominio_fixtures import cab, det, pag


def test_agrupa_con_claves_de_distinto_tipo():
    [d] = armar_documentos([cab()], [det()], [pag()], [{"pk_cliente": 1520, "nombre": "Obs", "valor": " "}])
    assert d.pk_cliente == "1520" and d.ruc == "1790011674001"
    assert len(d.detalles) == 1 and len(d.pagos) == 1 and d.info_adicional == []


def test_linea_con_dos_impuestos():
    filas = [det(), det(impuesto_codigo="3", impuesto_codigo_porcentaje="3051", impuesto_tarifa=Decimal("5"),
                     impuesto_valor=Decimal("0.5"))]
    [d] = armar_documentos([cab()], filas, [pag()], [])
    assert len(d.detalles) == 1 and len(d.detalles[0]["impuestos"]) == 2


def test_lineas_ordenadas_por_linea():
    filas = [det(linea=2, codigo_principal="B"), det(linea=1, codigo_principal="A")]
    [d] = armar_documentos([cab()], filas, [pag()], [])
    assert [x["codigo_principal"] for x in d.detalles] == ["A", "B"]


def test_secuencial_numerico_se_rellena():
    [d] = armar_documentos([cab(secuencial=Decimal("123"))], [det()], [pag()], [])
    assert d.campos["secuencial"] == "000000123"


def test_totales_separados_de_campos():
    [d] = armar_documentos([cab()], [det()], [pag()], [])
    assert d.totales["importe_total"] == Decimal("11.50")
    assert "importe_total" not in d.campos and "ruc" not in d.campos and "pk_cliente" not in d.campos


def test_documento_sin_hijos():
    [d] = armar_documentos([cab()], [], [], [])
    assert d.detalles == [] and d.pagos == []


def test_normalizar_valor():
    assert normalizar_valor("  x ") == "x" and normalizar_valor("  ") is None
    assert normalizar_valor(date(2026, 1, 2)) == "2026-01-02"
    assert normalizar_valor(3) == Decimal("3") and normalizar_valor(1.5) == Decimal("1.5")
    assert normalizar_valor(None) is None


def test_clave_pk():
    assert clave_pk(Decimal("1520")) == clave_pk(1520) == clave_pk(" 1520 ") == "1520"


def test_tipos():
    assert TIPOS["notas-credito"].clave_lista == "notas_credito" and len(TIPOS) == 6


def test_tipar_no_revienta_con_texto_no_numerico():
    from app.domain.ensamblado import tipar
    assert tipar("cantidad", "abc") == "abc" and tipar("ambiente", "x") == "x"
