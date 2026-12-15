import logging
from datetime import datetime, timedelta

import pytest

from app.application.consolidar import ConsolidarEmitidos
from app.application.ports import DocumentoEmitido
from app.domain.estados import CambioEstado
from tests.fakes import AHORA, FACT, RUC, RUC2, FakeApi, FakeFuente

FECHA_AUT = datetime(2026, 12, 14, 10)


@pytest.fixture
def fuente():
    f = FakeFuente()
    f.agregar("1", estado="EN_PROCESO")
    return f


@pytest.fixture
def api(fuente):
    return FakeApi(fuente)


def caso(fuente, api, max_mensaje=4000):
    return ConsolidarEmitidos(fuente, api, max_mensaje=max_mensaje, reloj=lambda: AHORA,
                              logger=logging.getLogger("test_consolidar"))


def emitida(api, estado, pk="1", clave="CA1", ruc=RUC):
    api.emitidas.setdefault(ruc, []).append(DocumentoEmitido(clave, pk, estado))


def test_autorizado_escribe_y_consolida(fuente, api):
    emitida(api, "AUTORIZADO")
    api.fechas["CA1"] = FECHA_AUT
    r = caso(fuente, api).ejecutar(FACT)
    assert fuente.cambios == [CambioEstado("1", "AUTORIZADO", AHORA, None, "CA1", FECHA_AUT)]
    assert api.consolidados == [(RUC, "CA1")] and (r.autorizados, r.consolidados) == (1, 1)


def test_consolida_despues_de_escribir(fuente, api):
    emitida(api, "AUTORIZADO")
    caso(fuente, api).ejecutar(FACT)
    assert api.escrito_al_consolidar == [True]


def test_no_autorizado_con_mensaje(fuente, api):
    emitida(api, "NO AUTORIZADO")
    api.mensajes["CA1"] = "ERROR 39 FIRMA INVALIDA"
    r = caso(fuente, api).ejecutar(FACT)
    c = fuente.cambios[0]
    assert (c.estado, c.mensaje, c.clave_acceso, c.fecha_autorizacion) == ("NO AUTORIZADO", "ERROR 39 FIRMA INVALIDA", "CA1", None)
    assert api.consolidados == [(RUC, "CA1")] and r.no_autorizados == 1


@pytest.mark.parametrize("estado", ["RECIBIDA", "DEVUELTA"])
def test_recibida_y_devuelta_no_se_consolidan(fuente, api, estado):
    emitida(api, estado)
    api.mensajes["CA1"] = "en proceso"
    caso(fuente, api).ejecutar(FACT)
    assert fuente.cambios[0].estado == estado and fuente.cambios[0].mensaje == "en proceso"
    assert api.consolidados == []


def test_api_pendiente_vuelve_a_pendiente(fuente, api):
    emitida(api, "PENDIENTE")
    r = caso(fuente, api).ejecutar(FACT)
    # lleva la clave para que el SQL compruebe que el documento es de este ERP
    assert fuente.cambios == [CambioEstado("1", "PENDIENTE", AHORA, clave_acceso="CA1",
                                           reclamado_antes_de=AHORA - timedelta(minutes=180))]
    assert api.consolidados == [] and r.devueltos_a_pendiente == 1


def test_api_pendiente_con_ruc_en_vuelo_no_se_toca(fuente, api):
    emitida(api, "PENDIENTE")
    caso(fuente, api).ejecutar(FACT, rucs_en_vuelo={RUC})
    assert fuente.cambios == []


def test_xml_generado_no_se_escribe(fuente, api):
    emitida(api, "XML_GENERADO")
    caso(fuente, api).ejecutar(FACT)
    assert fuente.cambios == [] and api.consolidados == []


def test_sin_pk_o_pk_inexistente(fuente, api):
    emitida(api, "AUTORIZADO", pk=None, clave="CA9")
    emitida(api, "AUTORIZADO", pk="999", clave="CA8")
    r = caso(fuente, api).ejecutar(FACT)
    assert api.consolidados == [] and r.sin_documento == 2


def test_falla_consolidar_no_revierte(fuente, api):
    emitida(api, "AUTORIZADO")
    api.falla_consolidar.add("CA1")
    r = caso(fuente, api).ejecutar(FACT)
    assert fuente.estado("1") == "AUTORIZADO" and r.errores == 1 and r.consolidados == 0


def test_falla_escritura_no_consolida(fuente, api):
    emitida(api, "AUTORIZADO")
    fuente.falla_escritura.add("1")
    r = caso(fuente, api).ejecutar(FACT)
    assert api.consolidados == [] and r.errores == 1


def test_falla_un_ruc_sigue_con_otro(fuente, api):
    fuente.agregar("2", ruc=RUC2, estado="EN_PROCESO")
    api.falla_consultar.add(RUC)
    emitida(api, "AUTORIZADO", pk="2", clave="CA2", ruc=RUC2)
    r = caso(fuente, api).ejecutar(FACT)
    assert api.consolidados == [(RUC2, "CA2")] and r.errores == 1


def test_rucs_extra_se_suman(api):
    fuente = FakeFuente()
    fuente.agregar("1", estado="AUTORIZADO")  # rucs_en_curso no lo devuelve
    api.fuente = fuente
    emitida(api, "AUTORIZADO")
    caso(fuente, api).ejecutar(FACT, rucs_extra={RUC})
    assert api.consolidados == [(RUC, "CA1")]


def test_falla_fecha_autorizacion_escribe_sin_fecha_y_no_consolida(fuente, api):
    # consolidar sacaría el documento de consultar-emitidas y la fecha no se completaría nunca
    emitida(api, "AUTORIZADO")
    api.falla_fecha.add("CA1")
    caso(fuente, api).ejecutar(FACT)
    assert fuente.cambios[0].estado == "AUTORIZADO" and fuente.cambios[0].fecha_autorizacion is None
    assert api.consolidados == []


def test_falla_mensaje_no_consolida(fuente, api):
    emitida(api, "NO AUTORIZADO")
    api.falla_mensaje.add("CA1")
    caso(fuente, api).ejecutar(FACT)
    assert fuente.cambios[0].estado == "NO AUTORIZADO" and api.consolidados == []


def test_mensaje_recortado(fuente, api):
    emitida(api, "NO AUTORIZADO")
    api.mensajes["CA1"] = "y" * 5000
    caso(fuente, api, max_mensaje=100).ejecutar(FACT)
    assert len(fuente.cambios[0].mensaje) == 100


def test_mensaje_recortado_por_bytes(fuente, api):
    emitida(api, "NO AUTORIZADO")
    api.mensajes["CA1"] = "é" * 3000
    caso(fuente, api, max_mensaje=4000).ejecutar(FACT)
    assert len(fuente.cambios[0].mensaje.encode("utf-8")) <= 4000


def test_estado_desconocido_se_registra(fuente, api, caplog):
    emitida(api, "ERROR")
    with caplog.at_level(logging.WARNING, logger="test_consolidar"):
        caso(fuente, api).ejecutar(FACT)
    assert fuente.cambios == [] and api.consolidados == []
    assert any(getattr(x, "evento", "") == "consolidar.estado_desconocido" for x in caplog.records)
