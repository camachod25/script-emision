"""Contrato genérico entre el script y los .sql de cada ERP (ver spec §6)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Engine

from app.domain import campos
from app.domain.tipos import TipoDocumento
from app.infrastructure.sql.cargador import CargadorSql

CONSULTAS: dict[str, frozenset[str]] = {
    "pendientes": campos.CABECERA_OBLIGATORIOS,
    "detalles": campos.LINEA_OBLIGATORIOS,
    "pagos": campos.PAGO_OBLIGATORIOS,
    "info_adicional": campos.INFO_OBLIGATORIOS,
    "rucs_en_curso": frozenset({"ruc"}),
}

OPCIONALES: dict[str, frozenset[str]] = {
    "pendientes": campos.CABECERA_OPCIONALES,
    "detalles": campos.LINEA_OPCIONALES,
    "pagos": campos.PAGO_OPCIONALES,
}

ESCRITURAS: dict[str, frozenset[str]] = {
    "reclamar": frozenset({"pk_cliente", "fecha_proceso"}),
    "actualizar_estado": frozenset({
        "pk_cliente", "estado", "mensaje", "clave_acceso", "fecha_autorizacion", "fecha_proceso", "reclamado_antes_de",
    }),
}

OBLIGATORIOS = frozenset({"pendientes", "detalles", "pagos", "reclamar", "actualizar_estado", "rucs_en_curso"})


def consultas_de(tipo: TipoDocumento) -> dict[str, frozenset[str]]:
    """Consultas del tipo y sus columnas obligatorias."""
    consultas = {n: c for n, c in CONSULTAS.items() if n != "pagos" or tipo.lleva_pagos}
    consultas["pendientes"] |= tipo.campos_extra
    return consultas


def obligatorios_de(tipo: TipoDocumento) -> frozenset[str]:
    """Archivos .sql que debe tener la carpeta del tipo."""
    return OBLIGATORIOS if tipo.lleva_pagos else OBLIGATORIOS - {"pagos"}


_LITERAL_O_COMENTARIO = re.compile(r"('(?:[^']|'')*')|(--[^\n]*)|(/\*.*?\*/)", re.DOTALL)


def parametros_de(sql: str) -> set[str]:
    """Parámetros :nombre tal como los ve SQLAlchemy al ejecutar (incluye los de comentarios y literales con ' :x')."""
    return set(text(sql).compile().params)


def sin_comentarios(sql: str) -> str:
    """Quita comentarios -- y /* */ respetando los literales de texto."""
    return _LITERAL_O_COMENTARIO.sub(lambda m: m.group(1) or " ", sql)


def usa_pks(sql: str) -> bool:
    return "pks" in parametros_de(sql)


def preparar(sql: str):
    """text() con :pks como lista expandible si la sentencia lo usa."""
    sentencia = text(sql)
    if usa_pks(sql):
        sentencia = sentencia.bindparams(bindparam("pks", expanding=True))
    return sentencia


@dataclass
class ResultadoValidacion:
    errores: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)


def validar_contrato(engine: Engine, cargador: CargadorSql) -> ResultadoValidacion:
    r = ResultadoValidacion()
    tipos = cargador.tipos_activos()
    if not tipos:
        r.errores.append(f"{cargador.sql_dir}: no hay carpetas de tipos de comprobante (p. ej. facturas/)")
        return r

    for tipo in tipos:
        consultas, obligatorios = consultas_de(tipo), obligatorios_de(tipo)
        for nombre in sorted(obligatorios | {"info_adicional"}):
            archivo = f"{tipo.url}/{nombre}.sql"
            sql = cargador.sentencia(tipo, nombre)
            if sql is None:
                if nombre in obligatorios:
                    r.errores.append(f"{archivo}: falta el archivo (o está vacío)")
                continue
            if nombre in ESCRITURAS:
                _validar_escritura(archivo, nombre, sql, r)
            else:
                _validar_consulta(engine, archivo, nombre, sql, consultas[nombre], r)
    return r


def _validar_escritura(archivo: str, nombre: str, sql: str, r: ResultadoValidacion) -> None:
    usados = parametros_de(sql)
    desconocidos = usados - ESCRITURAS[nombre]
    if desconocidos:
        r.errores.append(
            f"{archivo}: parámetros desconocidos {sorted(desconocidos)}; permitidos: {sorted(ESCRITURAS[nombre])}"
        )
    if "pk_cliente" not in parametros_de(sin_comentarios(sql)):
        r.errores.append(f"{archivo}: debe usar el parámetro :pk_cliente (fuera de comentarios)")


def _validar_consulta(
    engine: Engine, archivo: str, nombre: str, sql: str, obligatorias: frozenset[str], r: ResultadoValidacion
) -> None:
    # Se ejecuta la consulta tal cual (sin envolverla: un "-- comentario" final o un ORDER BY en subconsulta romperían
    # el envoltorio en algunos motores) y solo se leen los nombres de columna, sin traer filas.
    params = {"pks": ["0"]} if usa_pks(sql) else {}
    try:
        with engine.connect() as cx:
            resultado = cx.execute(preparar(sql), params)
            columnas = {c.lower() for c in resultado.keys()}
            resultado.close()
    except Exception as exc:
        r.errores.append(f"{archivo}: error al ejecutar la consulta: {_primera_linea(exc)}")
        return
    faltantes = obligatorias - columnas
    if faltantes:
        r.errores.append(f"{archivo}: faltan columnas {sorted(faltantes)}")
    sobrantes = columnas - obligatorias - OPCIONALES.get(nombre, frozenset())
    if sobrantes:
        r.advertencias.append(f"{archivo}: columnas que no usa el contrato (se ignoran): {sorted(sobrantes)}")


def _primera_linea(exc: Exception) -> str:
    texto = str(getattr(exc, "orig", None) or exc)
    return texto.strip().splitlines()[0] if texto.strip() else type(exc).__name__
