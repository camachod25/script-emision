"""Contrato genérico entre el script y los .sql de cada ERP (ver spec §6)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import bindparam, text
from sqlalchemy.engine import Engine

from app.infrastructure.sql.cargador import CargadorSql

OPCIONALES_PENDIENTES = frozenset({
    "direccion_comprador", "telefono_comprador", "correo_comprador", "propina", "moneda", "guia_remision",
    "total_sin_impuestos", "total_descuento", "total_impuestos", "importe_total",
})

CONSULTAS: dict[str, frozenset[str]] = {
    "pendientes": frozenset({
        "pk_cliente", "ruc", "ambiente", "tipo_emision", "cod_doc", "estab", "pto_emi", "secuencial",
        "fecha_emision", "tipo_id_comprador", "id_comprador", "razon_social_comprador",
    }),
    "detalles": frozenset({
        "pk_cliente", "linea", "codigo_principal", "descripcion", "cantidad", "precio_unitario", "descuento",
        "precio_total_sin_impuestos", "impuesto_codigo", "impuesto_codigo_porcentaje", "impuesto_tarifa",
        "impuesto_base_imponible", "impuesto_valor",
    }),
    "pagos": frozenset({"pk_cliente", "forma_pago", "total"}),
    "info_adicional": frozenset({"pk_cliente", "nombre", "valor"}),
    "rucs_en_curso": frozenset({"ruc"}),
}

OPCIONALES: dict[str, frozenset[str]] = {
    "pendientes": OPCIONALES_PENDIENTES,
    "detalles": frozenset({"codigo_auxiliar"}),
    "pagos": frozenset({"plazo", "unidad_tiempo"}),
}

ESCRITURAS: dict[str, frozenset[str]] = {
    "reclamar": frozenset({"pk_cliente", "fecha_proceso"}),
    "actualizar_estado": frozenset({
        "pk_cliente", "estado", "mensaje", "clave_acceso", "fecha_autorizacion", "fecha_proceso", "reclamado_antes_de",
    }),
}

OBLIGATORIOS = frozenset({"pendientes", "detalles", "pagos", "reclamar", "actualizar_estado", "rucs_en_curso"})

_LITERAL = re.compile(r"'(?:[^']|'')*'")
_PARAMETRO = re.compile(r"(?<![:\w]):([A-Za-z_]\w*)")


def parametros_de(sql: str) -> set[str]:
    """Nombres :param del SQL, sin contar literales de texto ni casts ::tipo."""
    return set(_PARAMETRO.findall(_LITERAL.sub("''", sql)))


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
        for nombre in sorted(OBLIGATORIOS | {"info_adicional"}):
            archivo = f"{tipo.url}/{nombre}.sql"
            sql = cargador.sentencia(tipo, nombre)
            if sql is None:
                if nombre in OBLIGATORIOS:
                    r.errores.append(f"{archivo}: falta el archivo (o está vacío)")
                continue
            if nombre in ESCRITURAS:
                _validar_escritura(archivo, nombre, sql, r)
            else:
                _validar_consulta(engine, archivo, nombre, sql, r)
    return r


def _validar_escritura(archivo: str, nombre: str, sql: str, r: ResultadoValidacion) -> None:
    usados = parametros_de(sql)
    desconocidos = usados - ESCRITURAS[nombre]
    if desconocidos:
        r.errores.append(
            f"{archivo}: parámetros desconocidos {sorted(desconocidos)}; permitidos: {sorted(ESCRITURAS[nombre])}"
        )
    if "pk_cliente" not in usados:
        r.errores.append(f"{archivo}: debe usar el parámetro :pk_cliente")


def _validar_consulta(engine: Engine, archivo: str, nombre: str, sql: str, r: ResultadoValidacion) -> None:
    envuelta = f"SELECT * FROM ({sql}) q WHERE 1=0"
    params = {"pks": ["0"]} if usa_pks(sql) else {}
    try:
        with engine.connect() as cx:
            columnas = {c.lower() for c in cx.execute(preparar(envuelta), params).keys()}
    except Exception as exc:
        r.errores.append(f"{archivo}: error al ejecutar la consulta: {_primera_linea(exc)}")
        return
    faltantes = CONSULTAS[nombre] - columnas
    if faltantes:
        r.errores.append(f"{archivo}: faltan columnas {sorted(faltantes)}")
    sobrantes = columnas - CONSULTAS[nombre] - OPCIONALES.get(nombre, frozenset())
    if sobrantes:
        r.advertencias.append(f"{archivo}: columnas que no usa el contrato (se ignoran): {sorted(sobrantes)}")


def _primera_linea(exc: Exception) -> str:
    texto = str(getattr(exc, "orig", None) or exc)
    return texto.strip().splitlines()[0] if texto.strip() else type(exc).__name__
