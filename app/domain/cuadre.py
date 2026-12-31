"""Validación de que los montos del documento cuadran antes de enviarlo al SRI."""

from __future__ import annotations

from decimal import Decimal

from app.domain.documento import Documento

TOLERANCIA = Decimal("0.01")
_CERO = Decimal("0")


def _d(v) -> Decimal:
    if v is None:
        return _CERO
    if isinstance(v, Decimal):
        return v
    try:
        return Decimal(str(v))
    except ArithmeticError:
        return _CERO


def _difiere(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) > TOLERANCIA


def validar_cuadre(doc: Documento) -> list[str]:
    errores: list[str] = []
    if not doc.detalles:
        errores.append("el documento no tiene líneas de detalle")
    if doc.lleva_pagos and not doc.pagos:
        errores.append("el documento no tiene pagos")

    suma_sin_impuestos = _CERO
    suma_impuestos = _CERO
    for i, linea in enumerate(doc.detalles, start=1):
        cantidad, precio = _d(linea.get("cantidad")), _d(linea.get("precio_unitario"))
        descuento, sin_imp = _d(linea.get("descuento")), _d(linea.get("precio_total_sin_impuestos"))
        esperado = cantidad * precio - descuento
        if _difiere(esperado, sin_imp):
            errores.append(
                f"línea {i}: cantidad x precio_unitario - descuento = {esperado:.2f} "
                f"y precio_total_sin_impuestos = {sin_imp:.2f}"
            )
        suma_sin_impuestos += sin_imp
        if not linea.get("impuestos"):
            errores.append(f"línea {i}: no tiene impuesto (código de impuesto vacío)")
        for imp in linea.get("impuestos") or []:
            if imp.get("codigo") is None:
                errores.append(f"línea {i}: impuesto sin código")
            base = _d(imp.get("base_imponible"))
            if _difiere(base, sin_imp):
                errores.append(
                    f"línea {i}: base_imponible del impuesto {imp.get('codigo')} = {base:.2f} "
                    f"y precio_total_sin_impuestos = {sin_imp:.2f}"
                )
            suma_impuestos += _d(imp.get("valor"))

    totales = doc.totales
    if doc.detalles:
        if "total_sin_impuestos" in totales and _difiere(totales["total_sin_impuestos"], suma_sin_impuestos):
            errores.append(
                f"total_sin_impuestos = {totales['total_sin_impuestos']:.2f} y suma de líneas = {suma_sin_impuestos:.2f}"
            )
        if "total_impuestos" in totales and _difiere(totales["total_impuestos"], suma_impuestos):
            errores.append(
                f"total_impuestos = {totales['total_impuestos']:.2f} y suma de impuestos = {suma_impuestos:.2f}"
            )
        if "importe_total" in totales:
            calculado = suma_sin_impuestos + suma_impuestos + _d(doc.campos.get("propina"))
            if _difiere(totales["importe_total"], calculado):
                errores.append(f"importe_total = {totales['importe_total']:.2f} y calculado = {calculado:.2f}")

    if doc.lleva_pagos and doc.pagos and "importe_total" in totales:
        suma_pagos = sum((_d(p.get("total")) for p in doc.pagos), _CERO)
        if _difiere(suma_pagos, totales["importe_total"]):
            errores.append(f"suma de pagos = {suma_pagos:.2f} e importe_total = {totales['importe_total']:.2f}")
    return errores
