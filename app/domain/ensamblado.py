"""Arma Documentos a partir de filas genéricas (claves en minúsculas) del contrato SQL."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.domain import campos as c
from app.domain.documento import Documento
from app.domain.tipos import TIPOS, TipoDocumento

CAMPOS_TOTALES = c.CABECERA_TOTALES

_CAMPOS_IMPUESTO = c.IMPUESTO
_PREFIJO_IMPUESTO = "impuesto_"

_CABECERA_PAYLOAD = (c.CABECERA_OBLIGATORIOS | c.CABECERA_OPCIONALES) - {"pk_cliente", "ruc", *c.CABECERA_TOTALES}
_LINEA_PAYLOAD = (c.LINEA_OBLIGATORIOS | c.LINEA_OPCIONALES) - {"pk_cliente", "linea"}
_PAGO_PAYLOAD = (c.PAGO_OBLIGATORIOS | c.PAGO_OPCIONALES) - {"pk_cliente"}


def tipar(campo: str, valor: Any) -> Any:
    """Tipo que espera la API: enteros, montos (Decimal) o texto (códigos numéricos incluidos)."""
    if valor is None:
        return None
    if campo in c.MONTOS:
        if isinstance(valor, Decimal):
            return valor
        try:
            return Decimal(str(valor))
        except ArithmeticError:
            return valor  # la API lo rechaza con un mensaje que queda en ERROR_ENVIO
    if campo in c.ENTEROS:
        try:
            numero = Decimal(str(valor))
        except ArithmeticError:
            return valor
        return int(numero) if numero == numero.to_integral_value() else valor
    if isinstance(valor, Decimal):
        return str(int(valor)) if valor == valor.to_integral_value() else str(valor)
    return valor


def _campos(fila: dict, permitidos) -> dict:
    return {k: tipar(k, v) for k, v in fila.items() if k in permitidos}


def normalizar_valor(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        return v or None
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    return v


def clave_pk(v: Any) -> str:
    if isinstance(v, Decimal) and v == v.to_integral_value():
        return str(int(v))
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _normalizar_fila(fila: dict) -> dict:
    return {k: normalizar_valor(v) for k, v in fila.items()}


def _secuencial(v: Any) -> Any:
    if isinstance(v, Decimal):
        return str(int(v)).zfill(9)
    return v


def armar_documentos(
    cabeceras: list[dict], detalles: list[dict], pagos: list[dict], info: list[dict],
    tipo: TipoDocumento = TIPOS["facturas"],
) -> list[Documento]:
    lineas: dict[str, dict[Any, dict]] = defaultdict(dict)
    for fila in detalles:
        pk = clave_pk(fila["pk_cliente"])
        f = _normalizar_fila(fila)
        numero = f.get("linea")
        impuesto = {k: tipar(k, f.get(_PREFIJO_IMPUESTO + k)) for k in _CAMPOS_IMPUESTO}
        linea = lineas[pk].get(numero)
        if linea is None:
            linea = _campos(f, _LINEA_PAYLOAD)
            linea["impuestos"] = []
            linea["_orden"] = numero
            lineas[pk][numero] = linea
        if any(v is not None for v in impuesto.values()):
            linea["impuestos"].append(impuesto)

    pagos_por_pk: dict[str, list[dict]] = defaultdict(list)
    for fila in pagos:
        f = _normalizar_fila(fila)
        pagos_por_pk[clave_pk(fila["pk_cliente"])].append(_campos(f, _PAGO_PAYLOAD))

    info_por_pk: dict[str, list[dict]] = defaultdict(list)
    for fila in info:
        f = _normalizar_fila(fila)
        if f.get("valor") is None or f.get("nombre") is None:
            continue
        info_por_pk[clave_pk(fila["pk_cliente"])].append({"nombre": tipar("nombre", f["nombre"]),
                                                           "valor": tipar("texto", f["valor"])})

    documentos = []
    for cabecera in cabeceras:
        pk = clave_pk(cabecera["pk_cliente"])
        f = _normalizar_fila(cabecera)
        totales = {k: f[k] for k in CAMPOS_TOTALES if f.get(k) is not None}
        if "secuencial" in f:
            f["secuencial"] = _secuencial(f["secuencial"])
        campos = _campos(f, _CABECERA_PAYLOAD | tipo.campos_extra)
        ordenadas = sorted(lineas.get(pk, {}).values(), key=lambda l: (l["_orden"] is None, l["_orden"]))
        documentos.append(Documento(
            pk_cliente=pk,
            ruc=tipar("ruc", f.get("ruc")) or "",
            campos=campos,
            totales=totales,
            detalles=[{k: v for k, v in l.items() if k != "_orden"} for l in ordenadas],
            pagos=pagos_por_pk.get(pk, []),
            info_adicional=info_por_pk.get(pk, []),
            lleva_pagos=tipo.lleva_pagos,
        ))
    return documentos
