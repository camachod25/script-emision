"""Tipos de comprobante de la API de emisión: ruta (url) y nombre de la lista en el body."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TipoDocumento:
    url: str
    clave_lista: str


TIPOS: dict[str, TipoDocumento] = {
    t.url: t
    for t in (
        TipoDocumento("facturas", "facturas"),
        TipoDocumento("notas-credito", "notas_credito"),
        TipoDocumento("notas-debito", "notas_debito"),
        TipoDocumento("liquidaciones", "liquidaciones"),
        TipoDocumento("retenciones", "retenciones"),
        TipoDocumento("guias-remision", "guias_remision"),
    )
}
