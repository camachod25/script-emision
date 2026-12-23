import base64
import json
import logging
from datetime import datetime

import pytest
import requests
import responses

from app.application.ports import ApiError, DocumentoEmitido, EstadoTarea, Rechazo
from app.domain.tipos import TIPOS
from app.infrastructure.api.http_api import HttpApiEmision

URL = "http://api"
RUC = "1790011674001"
FACT = TIPOS["facturas"]
BASE = f"{URL}/api/emitidos/facturas"


class Reloj:
    def __init__(self):
        self.t = 0.0
        self.esperas = []

    def sleep(self, s):
        self.esperas.append(s)
        self.t += s

    def monotonic(self):
        return self.t


@pytest.fixture
def reloj():
    return Reloj()


@pytest.fixture
def api(reloj):
    return HttpApiEmision(URL, "run1", logging.getLogger("test_api"), timeout=5, poll_segundos=10,
                          poll_timeout=900, sleep=reloj.sleep, monotonic=reloj.monotonic)


@pytest.fixture
def rsps():
    with responses.RequestsMock() as r:
        yield r


def ok(data):
    return {"status": "success", "data": data}


def b64(texto):
    return base64.b64encode(texto.encode()).decode()


def test_recibir_devuelve_rechazos(api, rsps):
    rsps.post(f"{BASE}/recibir", json=ok({"message": "ok", "processed": 1,
              "errors": [{"documento": "1520", "error": "tarifa inválida"}, {"documento": None, "error": "x"}]}))
    assert api.recibir(FACT, RUC, [{"pk_cliente": "1520"}]) == [Rechazo("1520", "tarifa inválida"), Rechazo(None, "x")]
    assert json.loads(rsps.calls[0].request.body) == {"ruc": RUC, "facturas": [{"pk_cliente": "1520"}]}
    assert rsps.calls[0].request.headers["X-Request-ID"] == "run1-1"


def test_request_id_incremental(api, rsps):
    rsps.post(f"{BASE}/recibir", json=ok({"errors": []}))
    rsps.post(f"{BASE}/recibir", json=ok({"errors": []}))
    api.recibir(FACT, RUC, [])
    api.recibir(FACT, RUC, [])
    assert rsps.calls[1].request.headers["X-Request-ID"] == "run1-2"


def test_emitir_devuelve_task_id(api, rsps):
    rsps.post(f"{BASE}/emitir", json=ok({"message": "iniciada", "task_id": "t-1"}), status=202)
    assert api.emitir(FACT, RUC, "k1", [{"pk_cliente": "1"}]) == "t-1"
    assert json.loads(rsps.calls[0].request.body) == {"ruc": RUC, "clave_firma": "k1", "facturas": [{"pk_cliente": "1"}]}


def test_emitir_sin_clave_no_envia_clave_firma(api, rsps):
    rsps.post(f"{BASE}/emitir", json=ok({"task_id": "t-2"}), status=202)
    assert api.emitir(FACT, RUC, None, [{"pk_cliente": "1"}]) == "t-2"
    assert json.loads(rsps.calls[0].request.body) == {"ruc": RUC, "facturas": [{"pk_cliente": "1"}]}


def test_esperar_tarea_hasta_success(api, rsps, reloj):
    url = f"{BASE}/emitir/estado/t-1"
    rsps.get(url, json=ok({"state": "PENDING"}), status=202)
    rsps.get(url, json=ok({"state": "STARTED"}), status=202)
    rsps.get(url, json=ok({"state": "SUCCESS", "result": {}}), status=200)
    assert api.esperar_tarea(FACT, "t-1") == EstadoTarea("SUCCESS")
    assert reloj.esperas == [10, 10]


def test_esperar_tarea_failure(api, rsps):
    rsps.get(f"{BASE}/emitir/estado/t-1", json={"status": "error", "data": {"state": "FAILURE", "error": "firma inválida"}},
             status=500)
    assert api.esperar_tarea(FACT, "t-1") == EstadoTarea("FAILURE", "firma inválida")
    assert len(rsps.calls) == 1


def test_esperar_tarea_timeout(api, rsps, reloj):
    rsps.get(f"{BASE}/emitir/estado/t-1", json=ok({"state": "STARTED"}), status=202)
    assert api.esperar_tarea(FACT, "t-1").state == "TIMEOUT"
    assert reloj.t >= 900


def test_consultar_emitidas_lee_facturas_en_notas_credito(api, rsps):
    rsps.post(f"{URL}/api/emitidos/notas-credito/consultar-emitidas", json=ok({"message": "x", "facturas": [
        {"clave_acceso": "CA1", "pk_cliente": "7", "estado_sri": "AUTORIZADO"},
        {"clave_acceso": "CA2", "pk_cliente": None, "estado_sri": "RECIBIDA"},
    ]}))
    assert api.consultar_emitidas(TIPOS["notas-credito"], RUC) == [
        DocumentoEmitido("CA1", "7", "AUTORIZADO"), DocumentoEmitido("CA2", None, "RECIBIDA"),
    ]


def test_fecha_autorizacion_desde_xml(api, rsps):
    xml = ("<autorizacion><estado>AUTORIZADO</estado>"
           "<fechaAutorizacion>2026-12-14T10:00:00-05:00</fechaAutorizacion></autorizacion>")
    rsps.get(f"{BASE}/xml", json=ok({"xml": b64(xml), "mime_type": "application/xml"}))
    assert api.fecha_autorizacion(FACT, "123") == datetime(2026, 12, 14, 10, 0, 0)
    assert rsps.calls[0].request.params == {"clave_acceso": "123"}


def test_fecha_autorizacion_ausente(api, rsps):
    rsps.get(f"{BASE}/xml", json=ok({"xml": b64("<factura/>")}))
    assert api.fecha_autorizacion(FACT, "123") is None


def test_mensaje_sri(api, rsps):
    rsps.get(f"{BASE}/listar", json=ok({"items": [{"clave_acceso": "CA1", "mensaje_sri": "ERROR 43"}]}))
    assert api.mensaje_sri(FACT, RUC, "CA1") == "ERROR 43"
    assert rsps.calls[0].request.params == {"ruc": RUC, "clave_acceso": "CA1"}


def test_mensaje_sri_sin_items(api, rsps):
    rsps.get(f"{BASE}/listar", json=ok({"items": []}))
    assert api.mensaje_sri(FACT, RUC, "CA1") is None


def test_consolidar(api, rsps):
    rsps.post(f"{BASE}/consolidar", json=ok({"clave_acceso": "CA1", "message": "ok"}))
    api.consolidar(FACT, RUC, "CA1")
    assert json.loads(rsps.calls[0].request.body) == {"ruc": RUC, "clave_acceso": "CA1"}


def test_error_4xx_sin_reintento(api, rsps):
    rsps.post(f"{BASE}/recibir", json={"status": "error", "error": {"code": "NOT_FOUND", "message": "empresa no existe"}},
              status=404)
    with pytest.raises(ApiError, match="empresa no existe") as e:
        api.recibir(FACT, RUC, [])
    assert e.value.status == 404 and len(rsps.calls) == 1


def test_5xx_reintenta_y_falla(api, rsps, reloj):
    for _ in range(3):
        rsps.post(f"{BASE}/recibir", body="<html>Bad gateway</html>", status=502)
    with pytest.raises(ApiError):
        api.recibir(FACT, RUC, [])
    assert len(rsps.calls) == 3 and reloj.esperas == [1, 2]


def test_5xx_reintenta_y_se_recupera(api, rsps):
    rsps.post(f"{BASE}/recibir", body="x", status=503)
    rsps.post(f"{BASE}/recibir", json=ok({"errors": []}))
    assert api.recibir(FACT, RUC, []) == []


def test_conexion_caida(api, rsps):
    for _ in range(3):
        rsps.post(f"{BASE}/recibir", body=requests.ConnectionError("refused"))
    with pytest.raises(ApiError, match="refused"):
        api.recibir(FACT, RUC, [])


def test_body_no_json_con_200(api, rsps):
    rsps.post(f"{BASE}/recibir", body="<html>ok</html>", status=200)
    with pytest.raises(ApiError, match="JSON"):
        api.recibir(FACT, RUC, [])


def test_contadores(api, rsps):
    rsps.post(f"{BASE}/recibir", json=ok({"errors": []}))
    rsps.post(f"{BASE}/recibir", json={"status": "error", "error": {"message": "x"}}, status=400)
    api.recibir(FACT, RUC, [])
    with pytest.raises(ApiError):
        api.recibir(FACT, RUC, [])
    assert (api.llamadas_ok, api.llamadas_fallidas) == (1, 1)


def test_no_registra_body(api, rsps, caplog):
    rsps.post(f"{BASE}/emitir", json=ok({"task_id": "t"}), status=202)
    with caplog.at_level(logging.DEBUG, logger="test_api"):
        api.emitir(FACT, RUC, "clave-secreta", [{"pk_cliente": "1"}])
    assert "clave-secreta" not in caplog.text
    assert any(getattr(r, "evento", None) == "api.request" for r in caplog.records)
    assert all("clave-secreta" not in str(getattr(r, "ctx", "")) for r in caplog.records)


def test_emitir_no_reintenta_5xx_y_es_ambiguo(api, rsps):
    rsps.post(f"{BASE}/emitir", body="<html>502</html>", status=502)
    with pytest.raises(ApiError) as e:
        api.emitir(FACT, RUC, "k1", [])
    assert e.value.ambiguo is True and len(rsps.calls) == 1


def test_emitir_read_timeout_es_ambiguo(api, rsps):
    rsps.post(f"{BASE}/emitir", body=requests.ReadTimeout("read timed out"))
    with pytest.raises(ApiError) as e:
        api.emitir(FACT, RUC, "k1", [])
    assert e.value.ambiguo is True and len(rsps.calls) == 1


def test_emitir_reintenta_si_no_conecto(api, rsps):
    rsps.post(f"{BASE}/emitir", body=requests.ConnectionError("refused"))
    rsps.post(f"{BASE}/emitir", json=ok({"task_id": "t-9"}), status=202)
    assert api.emitir(FACT, RUC, "k1", []) == "t-9"


def test_error_4xx_no_es_ambiguo(api, rsps):
    rsps.post(f"{BASE}/emitir", json={"status": "error", "error": {"message": "clave_firma es obligatorio"}}, status=400)
    with pytest.raises(ApiError) as e:
        api.emitir(FACT, RUC, "", [])
    assert e.value.ambiguo is False
