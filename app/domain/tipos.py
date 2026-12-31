"""Tipos de comprobante de la API de emisión, con lo que distingue a cada uno declarado como dato."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TipoDocumento:
    url: str
    clave_lista: str
    campos_extra: frozenset[str] = frozenset()  # columnas obligatorias de cabecera propias del tipo
    lleva_pagos: bool = True


TIPOS: dict[str, TipoDocumento] = {
    t.url: t
    for t in (
        TipoDocumento("facturas", "facturas"),
        TipoDocumento(
            "notas-credito", "notas_credito",
            campos_extra=frozenset({
                "cod_doc_modificado", "num_doc_modificado", "fecha_emision_doc_sustento", "motivo",
            }),
            lleva_pagos=False,
        ),
        TipoDocumento("notas-debito", "notas_debito"),
        TipoDocumento("liquidaciones", "liquidaciones"),
        TipoDocumento("retenciones", "retenciones"),
        TipoDocumento("guias-remision", "guias_remision"),
    )
}
