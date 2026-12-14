from app.domain.ensamblado import armar_documentos
from tests.dominio_fixtures import cab, det, pag


def test_payload():
    p = armar_documentos([cab()], [det()], [pag()], [])[0].to_payload()
    assert p["pk_cliente"] == "1520" and p["estado_consolidacion"] == "P"
    assert p["fecha_emision"] == "2026-12-14" and p["razon_social_comprador"] == "María"
    assert "correo_comprador" not in p and "ruc" not in p and "importe_total" not in p
    assert p["detalles"][0]["impuestos"] == [
        {"codigo": "2", "codigo_porcentaje": "4", "tarifa": 15.0, "base_imponible": 10.0, "valor": 1.5}
    ]
    assert "linea" not in p["detalles"][0] and "pk_cliente" not in p["detalles"][0]
    assert p["pagos"] == [{"forma_pago": "01", "total": 11.5}]
    assert p["propina"] == 0.0 and isinstance(p["propina"], float)


def test_info_adicional_en_payload():
    p = armar_documentos([cab()], [det()], [pag()], [{"pk_cliente": "1520", "nombre": "Obs", "valor": "Gracias"}])[0].to_payload()
    assert p["info_adicional"] == [{"nombre": "Obs", "valor": "Gracias"}]
