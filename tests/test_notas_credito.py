import shutil

from app.domain.cuadre import validar_cuadre
from app.domain.ensamblado import armar_documentos
from app.domain.tipos import TIPOS
from app.infrastructure.sql.cargador import CargadorSql
from app.infrastructure.sql.contrato import validar_contrato
from app.infrastructure.sql.fuente_sql import SqlFuenteDocumentos
from tests.dominio_fixtures import cab, det, pag
from tests.sql_fixtures import PERFIL_NOTAS, crear_erp

NC = TIPOS["notas-credito"]
EXTRA = {"cod_doc_modificado": "01", "num_doc_modificado": "001-002-000000003",
         "fecha_emision_doc_sustento": "2026-12-14", "motivo": "Devolución"}


def test_payload_y_cuadre_sin_pagos():
    doc = armar_documentos([cab(cod_doc="04", **EXTRA)], [det()], [], [], NC)[0]
    p = doc.to_payload()
    assert validar_cuadre(doc) == [] and "pagos" not in p
    assert {k: p[k] for k in EXTRA} == EXTRA


def test_campos_de_nota_no_van_en_facturas():
    p = armar_documentos([cab(**EXTRA)], [det()], [pag()], [])[0].to_payload()
    assert not EXTRA.keys() & p.keys()


def test_contrato_valido_sin_pagos_sql():
    r = validar_contrato(crear_erp(), CargadorSql(PERFIL_NOTAS))
    assert r.errores == [] and r.advertencias == []


def test_contrato_exige_motivo(tmp_path):
    destino = tmp_path / "perfil"
    shutil.copytree(PERFIL_NOTAS, destino)
    a = destino / "notas-credito" / "pendientes.sql"
    a.write_text(a.read_text().replace("AS motivo", "AS mot"))
    r = validar_contrato(crear_erp(), CargadorSql(destino))
    assert any("notas-credito/pendientes.sql" in e and "motivo" in e for e in r.errores)


def test_fuente_no_lee_pagos():
    assert SqlFuenteDocumentos(crear_erp(), CargadorSql(PERFIL_NOTAS)).pagos(NC, ["1"]) == []
