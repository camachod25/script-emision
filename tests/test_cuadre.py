from decimal import Decimal

from app.domain.cuadre import validar_cuadre
from app.domain.ensamblado import armar_documentos
from tests.dominio_fixtures import cab, det, pag


def _doc(c=None, d=None, p=None):
    return armar_documentos([c or cab()], [det()] if d is None else d, [pag()] if p is None else p, [])[0]


def test_cuadra():
    assert validar_cuadre(_doc()) == []


def test_linea_no_cuadra():
    errores = validar_cuadre(_doc(d=[det(precio_total_sin_impuestos=Decimal("9"), impuesto_base_imponible=Decimal("9"))]))
    assert any("línea 1" in e for e in errores)


def test_impuesto_no_cuadra():
    errores = validar_cuadre(_doc(d=[det(impuesto_base_imponible=Decimal("8"))]))
    assert any("impuesto" in e for e in errores)


def test_totales_cabecera_no_cuadran():
    errores = validar_cuadre(_doc(c=cab(importe_total=Decimal("12")), p=[pag(total=Decimal("12"))]))
    assert any("importe_total" in e for e in errores)


def test_pagos_no_cuadran():
    errores = validar_cuadre(_doc(p=[pag(total=Decimal("10"))]))
    assert any("pagos" in e for e in errores)


def test_sin_lineas():
    assert any("líneas" in e for e in validar_cuadre(_doc(d=[])))


def test_sin_pagos():
    assert any("pagos" in e for e in validar_cuadre(_doc(p=[])))


def test_tolerancia():
    assert validar_cuadre(_doc(d=[det(precio_unitario=Decimal("10.01"))])) == []
    assert validar_cuadre(_doc(d=[det(precio_unitario=Decimal("10.02"))])) != []


def test_totales_opcionales():
    c = cab()
    for k in ("importe_total", "total_sin_impuestos", "total_impuestos"):
        c.pop(k)
    assert validar_cuadre(_doc(c=c)) == []


def test_linea_sin_impuesto():
    d = det(impuesto_codigo=None, impuesto_codigo_porcentaje=None, impuesto_tarifa=None,
            impuesto_base_imponible=None, impuesto_valor=None)
    doc = _doc(d=[d])
    assert doc.detalles[0]["impuestos"] == []
    assert any("línea 1" in e and "impuesto" in e for e in validar_cuadre(doc))
