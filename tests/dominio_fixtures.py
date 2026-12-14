from datetime import datetime
from decimal import Decimal


def cab(**over):
    base = {
        "pk_cliente": Decimal("1520"), "ruc": "1790011674001", "ambiente": "1", "tipo_emision": "1",
        "cod_doc": "01", "estab": "001", "pto_emi": "002", "secuencial": "000000123",
        "fecha_emision": datetime(2026, 12, 14), "tipo_id_comprador": "05", "id_comprador": "0102030405",
        "razon_social_comprador": " María ", "correo_comprador": "", "propina": Decimal("0"),
        "importe_total": Decimal("11.50"), "total_sin_impuestos": Decimal("10.00"),
        "total_impuestos": Decimal("1.50"),
    }
    base.update(over)
    return base


def det(**over):
    base = {
        "pk_cliente": 1520, "linea": 1, "codigo_principal": "P1", "descripcion": "Prod",
        "cantidad": Decimal("1"), "precio_unitario": Decimal("10"), "descuento": Decimal("0"),
        "precio_total_sin_impuestos": Decimal("10"), "impuesto_codigo": "2",
        "impuesto_codigo_porcentaje": "4", "impuesto_tarifa": Decimal("15"),
        "impuesto_base_imponible": Decimal("10"), "impuesto_valor": Decimal("1.5"),
    }
    base.update(over)
    return base


def pag(**over):
    base = {"pk_cliente": "1520", "forma_pago": "01", "total": Decimal("11.5")}
    base.update(over)
    return base
