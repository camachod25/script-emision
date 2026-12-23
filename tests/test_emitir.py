import logging
from decimal import Decimal

import pytest

from app.application.emitir import EmitirPendientes
from app.application.ports import ApiError, EstadoTarea, Rechazo
from tests.dominio_fixtures import det
from tests.fakes import AHORA, FACT, RUC, RUC2, FakeApi, FakeFuente


@pytest.fixture
def fuente():
    f = FakeFuente()
    for pk in "123":
        f.agregar(pk)
    return f


@pytest.fixture
def api(fuente):
    return FakeApi(fuente)


def caso(fuente, api, claves=None, lote_emision=50, max_mensaje=4000, lote_maximo=500):
    return EmitirPendientes(
        fuente, api, {RUC: "k1", RUC2: "k2"} if claves is None else claves,
        lote_maximo=lote_maximo, lote_emision=lote_emision, max_mensaje=max_mensaje,
        reloj=lambda: AHORA, logger=logging.getLogger("test_emitir"),
    )


def test_flujo_feliz(fuente, api):
    r = caso(fuente, api).ejecutar(FACT)
    assert api.recibidos == [(RUC, ["1", "2", "3"])]
    assert api.emitidos == [(RUC, "k1", ["1", "2", "3"])]
    assert all(fuente.estado(pk) == "EN_PROCESO" for pk in "123")
    assert all(d["estado_consolidacion"] == "P" for d in api.emitidos_docs)
    assert (r.leidas, r.reclamadas, r.enviadas, r.rucs_tocados) == (3, 3, 3, {RUC})


def test_reclama_antes_de_llamar_a_la_api(fuente, api):
    caso(fuente, api).ejecutar(FACT)
    assert api.estados_vistos_al_recibir == ["EN_PROCESO"] * 3


def test_reclamo_fallido_no_se_envia(fuente, api):
    fuente.no_reclamables.add("2")
    r = caso(fuente, api).ejecutar(FACT)
    assert api.recibidos == [(RUC, ["1", "3"])] and r.reclamadas == 2


def test_no_cuadra_error_envio(fuente, api):
    fuente.docs["2"]["det"] = [det(pk_cliente="2", precio_total_sin_impuestos=Decimal("9"),
                                   impuesto_base_imponible=Decimal("9"))]
    r = caso(fuente, api).ejecutar(FACT)
    assert fuente.estado("2") == "ERROR_ENVIO" and "línea 1" in fuente.cambios[0].mensaje
    assert api.recibidos == [(RUC, ["1", "3"])] and r.no_cuadran == 1


def test_rechazo_en_recibir(fuente, api):
    api.rechazos["2"] = "tarifa inválida"
    r = caso(fuente, api).ejecutar(FACT)
    assert fuente.estado("2") == "ERROR_ENVIO" and fuente.cambios[0].mensaje == "tarifa inválida"
    assert api.emitidos == [(RUC, "k1", ["1", "3"])] and r.rechazadas == 1 and r.enviadas == 2


def test_todos_rechazados_no_llama_emitir(fuente, api):
    api.rechazos.update({"1": "x", "2": "x", "3": "x"})
    caso(fuente, api).ejecutar(FACT)
    assert api.emitidos == []


def test_rechazo_sin_documento_no_rompe(fuente, api):
    api.rechazos_extra = [Rechazo(None, "x"), Rechazo("999", "y")]
    r = caso(fuente, api).ejecutar(FACT)
    assert api.emitidos == [(RUC, "k1", ["1", "2", "3"])] and r.rechazadas == 0


def test_sin_clave_firma_usa_la_guardada_en_la_api(fuente, api):
    r = caso(fuente, api, claves={}).ejecutar(FACT)
    assert api.recibidos == [(RUC, ["1", "2", "3"])]
    assert api.emitidos == [(RUC, None, ["1", "2", "3"])]
    assert all(fuente.estado(pk) == "EN_PROCESO" for pk in "123") and r.enviadas == 3


def test_api_sin_clave_guardada_vuelve_a_pendiente(fuente, api):
    api.falla_emitir = ApiError("No hay clave guardada para la firma", ambiguo=False)
    r = caso(fuente, api, claves={}).ejecutar(FACT)
    assert all(fuente.estado(pk) == "PENDIENTE" for pk in "123") and r.devueltas_a_pendiente == 3


def test_falla_recibir_vuelve_a_pendiente(fuente, api):
    api.falla_recibir = ApiError("HTTP 502")
    r = caso(fuente, api).ejecutar(FACT)
    assert all(fuente.estado(pk) == "PENDIENTE" for pk in "123") and r.devueltas_a_pendiente == 3


def test_falla_emitir_vuelve_a_pendiente(fuente, api):
    api.rechazos["2"] = "tarifa"
    api.falla_emitir = ApiError("HTTP 502")
    r = caso(fuente, api).ejecutar(FACT)
    assert [fuente.estado(pk) for pk in "123"] == ["PENDIENTE", "ERROR_ENVIO", "PENDIENTE"]
    assert r.enviadas == 0


def test_tarea_failure_queda_en_proceso(fuente, api, caplog):
    api.estado_tarea = EstadoTarea("FAILURE", "firma inválida")
    with caplog.at_level(logging.ERROR, logger="test_emitir"):
        caso(fuente, api).ejecutar(FACT)
    assert all(fuente.estado(pk) == "EN_PROCESO" for pk in "123")
    assert any(getattr(x, "evento", "") == "emitir.tarea.failure" for x in caplog.records)


def test_tarea_timeout_marca_ruc_en_vuelo(fuente, api):
    api.estado_tarea = EstadoTarea("TIMEOUT", "sigue")
    assert caso(fuente, api).ejecutar(FACT).rucs_en_vuelo == {RUC}


def test_lotes_de_emision(api):
    fuente = FakeFuente()
    for pk in "12345":
        fuente.agregar(pk)
    api.fuente = fuente
    caso(fuente, api, lote_emision=2).ejecutar(FACT)
    assert [pks for _, _, pks in api.emitidos] == [["1", "2"], ["3", "4"], ["5"]]


def test_lote_maximo(fuente, api):
    assert caso(fuente, api, lote_maximo=2).ejecutar(FACT).leidas == 2


def test_agrupa_por_ruc(api):
    fuente = FakeFuente()
    fuente.agregar("1", ruc=RUC)
    fuente.agregar("2", ruc=RUC2)
    api.fuente = fuente
    caso(fuente, api).ejecutar(FACT)
    assert sorted(api.emitidos) == [(RUC2, "k2", ["2"]), (RUC, "k1", ["1"])]


def test_mensaje_recortado(fuente, api):
    api.rechazos["1"] = "x" * 5000
    caso(fuente, api, max_mensaje=4000).ejecutar(FACT)
    assert len(fuente.cambios[0].mensaje) == 4000


def test_otro_error_en_un_lote_no_detiene_el_siguiente(fuente, api):
    api.falla_emitir_lote = {1}
    caso(fuente, api, lote_emision=1).ejecutar(FACT)
    assert [fuente.estado(pk) for pk in "123"] == ["PENDIENTE", "EN_PROCESO", "EN_PROCESO"]


def test_error_al_escribir_no_detiene(fuente, api):
    api.rechazos["1"] = "x"
    fuente.falla_escritura.add("1")
    r = caso(fuente, api).ejecutar(FACT)
    assert r.enviadas == 2


def test_error_al_leer_pendientes(fuente, api):
    fuente.falla_lectura = True
    r = caso(fuente, api).ejecutar(FACT)
    assert r.leidas == 0 and api.recibidos == []


def test_falla_ambigua_de_emitir_queda_en_proceso(fuente, api):
    # la API pudo haber encolado la tarea: no se devuelve a PENDIENTE (evita doble envío)
    api.falla_emitir = ApiError("HTTP 502", ambiguo=True)
    r = caso(fuente, api).ejecutar(FACT)
    assert all(fuente.estado(pk) == "EN_PROCESO" for pk in "123")
    assert r.rucs_en_vuelo == {RUC} and r.devueltas_a_pendiente == 0


def test_mensaje_recortado_por_bytes(fuente, api):
    api.rechazos["1"] = "ñ" * 3000
    caso(fuente, api, max_mensaje=4000).ejecutar(FACT)
    assert len(fuente.cambios[0].mensaje.encode("utf-8")) <= 4000
