"""Arma Documentos a partir de filas genéricas (claves en minúsculas) del contrato SQL."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.domain.documento import Documento

CAMPOS_TOTALES = ("total_sin_impuestos", "total_descuento", "total_impuestos", "importe_total")

_CAMPOS_IMPUESTO = ("codigo", "codigo_porcentaje", "tarifa", "base_imponible", "valor")
_PREFIJO_IMPUESTO = "impuesto_"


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
    cabeceras: list[dict], detalles: list[dict], pagos: list[dict], info: list[dict]
) -> list[Documento]:
    lineas: dict[str, dict[Any, dict]] = defaultdict(dict)
    for fila in detalles:
        pk = clave_pk(fila["pk_cliente"])
        f = _normalizar_fila(fila)
        numero = f.get("linea")
        impuesto = {c: f.get(_PREFIJO_IMPUESTO + c) for c in _CAMPOS_IMPUESTO}
        linea = lineas[pk].get(numero)
        if linea is None:
            linea = {
                k: v for k, v in f.items()
                if k not in ("pk_cliente", "linea") and not k.startswith(_PREFIJO_IMPUESTO)
            }
            linea["impuestos"] = []
            linea["_orden"] = numero
            lineas[pk][numero] = linea
        linea["impuestos"].append(impuesto)

    pagos_por_pk: dict[str, list[dict]] = defaultdict(list)
    for fila in pagos:
        f = _normalizar_fila(fila)
        pagos_por_pk[clave_pk(fila["pk_cliente"])].append({k: v for k, v in f.items() if k != "pk_cliente"})

    info_por_pk: dict[str, list[dict]] = defaultdict(list)
    for fila in info:
        f = _normalizar_fila(fila)
        if f.get("valor") is None or f.get("nombre") is None:
            continue
        info_por_pk[clave_pk(fila["pk_cliente"])].append({"nombre": f["nombre"], "valor": f["valor"]})

    documentos = []
    for cabecera in cabeceras:
        pk = clave_pk(cabecera["pk_cliente"])
        f = _normalizar_fila(cabecera)
        totales = {k: f[k] for k in CAMPOS_TOTALES if f.get(k) is not None}
        campos = {
            k: v for k, v in f.items()
            if k not in ("pk_cliente", "ruc") and k not in CAMPOS_TOTALES
        }
        if "secuencial" in campos:
            campos["secuencial"] = _secuencial(campos["secuencial"])
        ordenadas = sorted(lineas.get(pk, {}).values(), key=lambda l: (l["_orden"] is None, l["_orden"]))
        documentos.append(Documento(
            pk_cliente=pk,
            ruc=str(f.get("ruc") or ""),
            campos=campos,
            totales=totales,
            detalles=[{k: v for k, v in l.items() if k != "_orden"} for l in ordenadas],
            pagos=pagos_por_pk.get(pk, []),
            info_adicional=info_por_pk.get(pk, []),
        ))
    return documentos
