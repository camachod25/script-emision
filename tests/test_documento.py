from app.domain.ensamblado import armar_documentos
from tests.dominio_fixtures import cab, det, pag


def test_payload():
    p = armar_documentos([cab()], [det()], [pag()], [])[0].to_payload()
    assert p["pk_cliente"] == "1520" and p["estado_consolidacion"] == "P"
    assert p["fecha_emision"] == "2026-12-14" and p["razon_social_comprador"] == "María"
    assert "correo_comprador" not in p and "ruc" not in p and "importe_total" not in p
    assert p["detalles"][0]["impuestos"] == [
        {"codigo": 2, "codigo_porcentaje": 4, "tarifa": 15.0, "base_imponible": 10.0, "valor": 1.5}
    ]
    assert "linea" not in p["detalles"][0] and "pk_cliente" not in p["detalles"][0]
    assert p["pagos"] == [{"forma_pago": "01", "total": 11.5}]
    assert p["propina"] == 0.0 and isinstance(p["propina"], float)


def test_info_adicional_en_payload():
    p = armar_documentos([cab()], [det()], [pag()], [{"pk_cliente": "1520", "nombre": "Obs", "valor": "Gracias"}])[0].to_payload()
    assert p["info_adicional"] == [{"nombre": "Obs", "valor": "Gracias"}]


def test_columnas_fuera_del_contrato_no_van_al_payload():
    p = armar_documentos([cab(id=7, xml_autorizado="x")], [det(extra="y")], [pag(otra=1)], [])[0].to_payload()
    assert "id" not in p and "xml_autorizado" not in p
    assert "extra" not in p["detalles"][0] and "otra" not in p["pagos"][0]


def test_codigos_numericos_van_como_texto():
    from decimal import Decimal
    d = armar_documentos(
        [cab(id_comprador=Decimal("1712345678"), estab="001")],
        [det(codigo_principal=1520)],
        [pag(forma_pago=Decimal("20"))],
        [{"pk_cliente": "1520", "nombre": "Pedido", "valor": Decimal("15")}],
    )[0]
    p = d.to_payload()
    assert p["id_comprador"] == "1712345678" and p["detalles"][0]["codigo_principal"] == "1520"
    assert p["pagos"][0]["forma_pago"] == "20" and p["info_adicional"][0]["valor"] == "15"
    assert p["ambiente"] == 1 and p["detalles"][0]["impuestos"][0]["codigo"] == 2
    assert p["detalles"][0]["cantidad"] == 1.0
