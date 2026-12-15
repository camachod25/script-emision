"""Utilidades de texto del dominio."""

from __future__ import annotations


def recortar_bytes(texto: str | None, max_bytes: int) -> str | None:
    """Recorta a max_bytes en UTF-8 sin partir caracteres (VARCHAR2(n) en Oracle suele contar bytes)."""
    if texto is None:
        return None
    datos = texto.encode("utf-8")
    if len(datos) <= max_bytes:
        return texto
    return datos[:max_bytes].decode("utf-8", errors="ignore")
