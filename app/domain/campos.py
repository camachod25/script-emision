"""Campos del contrato genérico: lo único que pasa de las filas del ERP al payload de la API, y con qué tipo."""

from __future__ import annotations

CABECERA_OBLIGATORIOS = frozenset({
    "pk_cliente", "ruc", "ambiente", "tipo_emision", "cod_doc", "estab", "pto_emi", "secuencial",
    "fecha_emision", "tipo_id_comprador", "id_comprador", "razon_social_comprador",
})
CABECERA_TOTALES = ("total_sin_impuestos", "total_descuento", "total_impuestos", "importe_total")
CABECERA_OPCIONALES = frozenset({
    "direccion_comprador", "telefono_comprador", "correo_comprador", "propina", "moneda", "guia_remision",
    *CABECERA_TOTALES,
})

IMPUESTO = ("codigo", "codigo_porcentaje", "tarifa", "base_imponible", "valor")
LINEA_OBLIGATORIOS = frozenset({
    "pk_cliente", "linea", "codigo_principal", "descripcion", "cantidad", "precio_unitario", "descuento",
    "precio_total_sin_impuestos", *(f"impuesto_{c}" for c in IMPUESTO),
})
LINEA_OPCIONALES = frozenset({"codigo_auxiliar"})

PAGO_OBLIGATORIOS = frozenset({"pk_cliente", "forma_pago", "total"})
PAGO_OPCIONALES = frozenset({"plazo", "unidad_tiempo"})

INFO_OBLIGATORIOS = frozenset({"pk_cliente", "nombre", "valor"})

# Tipos que espera la API; el resto de los campos va como texto (aunque la columna sea numérica).
ENTEROS = frozenset({"ambiente", "tipo_emision", "codigo", "codigo_porcentaje", "plazo"})
MONTOS = frozenset({
    "cantidad", "precio_unitario", "descuento", "precio_total_sin_impuestos", "tarifa", "base_imponible", "valor",
    "total", "propina", *CABECERA_TOTALES,
})
