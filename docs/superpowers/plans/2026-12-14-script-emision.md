# script-emision Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Script de una sola pasada (Docker + cron) que lee del ERP del cliente las facturas pendientes con SQL
externo, las emite con la API `facturacion-electronica-emision` y consolida el resultado en el ERP, con logs diarios.

**Architecture:** Clean Architecture en `app/` (`domain` → `application` → `infrastructure` → `entrypoint`). El ERP se
lee y escribe solo a través de archivos `.sql` que cumplen un contrato genérico de nombres de columnas y parámetros
(SQLAlchemy `text()`), así que cambiar de motor o de cliente no toca el código. La API se consume por HTTP con
`requests`.

**Tech Stack:** Python 3.13, SQLAlchemy 2, oracledb (thin), requests, pytest, responses (mocks HTTP), SQLite en
memoria para probar el contrato SQL, Docker `python:3.13-slim`.

**Spec:** `docs/superpowers/specs/2026-12-14-script-emision-design.md` (leerlo completo antes de cada tarea; las
secciones citadas como §N son de ese documento).

## Global Constraints

- Python 3.13; dependencias: `SQLAlchemy~=2.0`, `oracledb~=2.0`, `requests~=2.32`; dev: `pytest~=8.3`, `responses~=0.25`.
- Estados del ERP: `PENDIENTE`, `EN_PROCESO`, `ERROR_ENVIO`; los de la API se guardan tal cual, salvo que `PENDIENTE`
  y `XML_GENERADO` de la API nunca se escriben en el ERP (§5.1).
- Cada documento enviado a la API lleva `"estado_consolidacion": "P"` y `pk_cliente` como texto (§3, §6.4).
- Solo se consolidan `AUTORIZADO` y `NO AUTORIZADO`, y siempre **después** del commit en el ERP (§5.3).
- Reclamar (`PENDIENTE → EN_PROCESO`) siempre antes de llamar a la API; solo sigue el documento si afectó 1 fila.
- El código no contiene nombres de tablas ni columnas de ningún ERP; todo el acceso al ERP pasa por `SQL_DIR`.
- Columnas de las consultas se comparan en minúsculas; cada `.sql` es una sentencia sin `;` final (se tolera y se
  quita un `;` final).
- Listas `:pks` en lotes de ≤ 1000.
- Tolerancia del cuadre: `Decimal("0.01")`.
- Logs: `script-emision-AAAA-MM-DD.log` en `LOG_DIR`, formato
  `AAAA-MM-DD HH:MM:SS | NIVEL   | run=<id> | <tipo> | <evento> | k=v ... | mensaje`; nunca registrar `clave_firma`,
  contraseña de `ERP_DB_URL` ni bodies.
- Header `X-Request-ID: <run_id>-<n>` en cada request a la API.
- Errores por documento/lote/RUC se registran y la ejecución sigue; solo los fatales (`CRITICAL`) terminan con
  código ≠ 0.
- Valores por defecto: `LOTE_MAXIMO=500`, `LOTE_EMISION=50`, `POLL_SEGUNDOS=10`, `POLL_TIMEOUT_SEGUNDOS=900`,
  `HTTP_TIMEOUT_SEGUNDOS=60`, `MAX_MENSAJE=4000`, `LOG_LEVEL=INFO`, `LOG_DIR=/app/logs`, `LOG_RETENCION_DIAS=30`.
- Textos de código y logs en español, como los repos hermanos.

## Review Focus

1. Oracle devuelve `pk_cliente` como `Decimal`/`int` en una consulta y otra los compara como texto: `Decimal('1520')`,
   `1520` y `'1520'` deben ser la misma clave al agrupar líneas, pagos e info con su cabecera (Task 3).
2. Un `.sql` con literales tipo `TO_CHAR(f, 'HH24:MI:SS')` no debe confundirse con parámetros `:MI`/`:SS` al validar
   el contrato (Task 4).
3. `consultar-emitidas` devuelve documentos de otro sistema del mismo RUC (sin `pk_cliente` o con uno que no existe en
   el ERP): no se escriben ni se consolidan, solo advertencia (Task 7).
4. La API responde HTML o un body no JSON (proxy caído, 502): se trata como `ApiError` y no revienta la ejecución
   (Task 5).
5. El mensaje del SRI supera `MAX_MENSAJE` o trae saltos de línea: se recorta antes de escribir y la línea del log
   sigue siendo una sola (Tasks 2, 6 y 7).

---

## File Structure

```
requirements.txt, requirements-dev.txt, pytest.ini, conftest.py
app/__init__.py
app/domain/tipos.py            TipoDocumento y TIPOS (los seis, por url)
app/domain/estados.py          constantes de estado, CambioEstado
app/domain/documento.py        Documento y to_payload()
app/domain/ensamblado.py       normalizar_valor, clave_pk, armar_documentos
app/domain/cuadre.py           validar_cuadre
app/application/ports.py       FuenteDocumentos, ApiEmision (Protocol), ApiError, DTOs de la API
app/application/eventos.py     log_evento()
app/application/emitir.py      EmitirPendientes, ResumenEmision
app/application/consolidar.py  ConsolidarEmitidos, ResumenConsolidacion
app/infrastructure/config.py           Settings, ConfigError
app/infrastructure/logging_setup.py    DailyFileHandler, LineaFormatter, FiltroSecretos, purgar_logs, configurar_logging, enmascarar_url
app/infrastructure/sql/cargador.py     CargadorSql
app/infrastructure/sql/contrato.py     reglas del contrato y validar_contrato
app/infrastructure/sql/fuente_sql.py   SqlFuenteDocumentos
app/infrastructure/api/http_api.py     HttpApiEmision
app/entrypoint/main.py                 CLI y composition root
sql/erp_finan_oracle/facturas/*.sql    perfil del primer cliente
tests/... (uno por módulo) y tests/sql_sqlite/facturas/*.sql (perfil de prueba)
Dockerfile, .dockerignore, .env.example, crontab.example
```

---

### Task 1: Proyecto base y configuración

**Files:**
- Create: `requirements.txt`, `requirements-dev.txt`, `pytest.ini` (`testpaths = tests`), `conftest.py` (agrega la raíz a `sys.path`, como `../script-sf/conftest.py`), `app/__init__.py` y `__init__.py` en cada paquete de `app/`, `app/infrastructure/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `ConfigError(Exception)`; `@dataclass(frozen=True) Settings` con campos `erp_db_url: str, sql_dir: Path, api_url: str, claves_firma: dict[str, str], lote_maximo: int, lote_emision: int, poll_segundos: float, poll_timeout_segundos: float, http_timeout_segundos: float, max_mensaje: int, log_level: str, log_dir: Path, log_retencion_dias: int`; `Settings.from_env(env: Mapping[str, str]) -> Settings`; `Settings.secretos() -> list[str]` (claves de firma + contraseña de la URL, sin vacíos).

- [ ] **Step 1: Instalar dependencias** — `. .venv/bin/activate && pip install -r requirements-dev.txt` termina sin errores.
- [ ] **Step 2: Write the failing tests**

```python
BASE = {"ERP_DB_URL": "oracle+oracledb://u:secreta@h:1521/?service_name=X", "SQL_DIR": "/sql", "API_URL": "http://web:5000/"}

def test_defaults():
    s = Settings.from_env(BASE)
    assert (s.lote_maximo, s.lote_emision, s.poll_segundos, s.poll_timeout_segundos) == (500, 50, 10, 900)
    assert (s.http_timeout_segundos, s.max_mensaje, s.log_level, s.log_retencion_dias) == (60, 4000, "INFO", 30)
    assert s.log_dir == Path("/app/logs") and s.api_url == "http://web:5000"   # sin "/" final

def test_claves_firma_por_ruc():
    s = Settings.from_env({**BASE, "CLAVE_FIRMA_1790011674001": "k1", "CLAVE_FIRMA_123": "x", "OTRA": "y"})
    assert s.claves_firma == {"1790011674001": "k1"}      # solo RUC de 13 dígitos

def test_faltan_obligatorias():
    with pytest.raises(ConfigError, match="ERP_DB_URL"):
        Settings.from_env({"SQL_DIR": "/sql", "API_URL": "http://x"})

def test_numero_invalido():
    with pytest.raises(ConfigError, match="LOTE_EMISION"):
        Settings.from_env({**BASE, "LOTE_EMISION": "abc"})

def test_secretos():
    s = Settings.from_env({**BASE, "CLAVE_FIRMA_1790011674001": "k1"})
    assert set(s.secretos()) == {"k1", "secreta"}
```

- [ ] **Step 3: Run** `pytest tests/test_config.py -v` — FAIL (módulo inexistente).
- [ ] **Step 4: Implement `Settings.from_env`** en `app/infrastructure/config.py`; la contraseña se obtiene con `sqlalchemy.engine.make_url(url).password`.
- [ ] **Step 5: Run** `pytest tests/test_config.py -v` — PASS.
- [ ] **Step 6: Commit** — `git add -A && git commit -m "feat: proyecto base y configuración por entorno"`

---

### Task 2: Logs diarios con purga

**Files:**
- Create: `app/infrastructure/logging_setup.py`, `app/application/eventos.py`
- Test: `tests/test_logging_setup.py`

**Interfaces:**
- Consumes: `Settings` (Task 1).
- Produces:
  - `log_evento(logger: logging.Logger, nivel: int, evento: str, mensaje: str, *, tipo: str | None = None, exc_info: bool = False, **ctx) -> None` — pasa `extra={"evento": evento, "tipo": tipo or "-", "ctx": ctx}`; omite `ctx` con valor `None`.
  - `LOGGER_NAME = "script_emision"`.
  - `class DailyFileHandler(logging.Handler)`: `__init__(directorio: Path, prefijo: str = "script-emision", hoy: Callable[[], date] = date.today)`; escribe en `<prefijo>-<AAAA-MM-DD>.log` (append, UTF-8) y cambia de archivo cuando cambia la fecha.
  - `class LineaFormatter(logging.Formatter)` con `run_id: str` — produce el formato de Global Constraints; reemplaza `\n` del mensaje por ` ⏎ ` y añade la traza en líneas siguientes.
  - `class FiltroSecretos(logging.Filter)`: `__init__(secretos: list[str])`; reemplaza cada secreto por `***` en el mensaje ya formateado y en los valores de `ctx`.
  - `purgar_logs(directorio: Path, retencion_dias: int, hoy: date, prefijo: str = "script-emision") -> int` — borra por la fecha del nombre; devuelve cuántos borró; `0` días = no borra; ignora archivos que no calzan `prefijo-AAAA-MM-DD.log`.
  - `enmascarar_url(url: str) -> str` — `make_url(url).render_as_string(hide_password=True)`.
  - `configurar_logging(settings: Settings, run_id: str) -> logging.Logger` — crea `log_dir`, purga (registra `logs.purga` INFO con la cantidad; error al borrar → WARNING), agrega handler de archivo y de stdout con el mismo formatter y filtro, nivel `settings.log_level`.

- [ ] **Step 1: Write the failing tests**

```python
def test_archivo_por_dia_y_cambio_de_fecha(tmp_path):
    dia = [date(2026, 12, 14)]
    h = DailyFileHandler(tmp_path, hoy=lambda: dia[0]); h.setFormatter(LineaFormatter(run_id="abc"))
    lg = logging.getLogger("t1"); lg.addHandler(h); lg.setLevel(logging.INFO)
    log_evento(lg, logging.INFO, "emitir.inicio", "uno", tipo="facturas", ruc="1790011674001")
    dia[0] = date(2026, 12, 15)
    log_evento(lg, logging.WARNING, "emitir.fin", "dos")
    a = (tmp_path / "script-emision-2026-12-14.log").read_text(encoding="utf-8")
    assert "| INFO    | run=abc | facturas | emitir.inicio | ruc=1790011674001 | uno" in a
    assert "dos" in (tmp_path / "script-emision-2026-12-15.log").read_text(encoding="utf-8")

def test_mensaje_multilinea_queda_en_una_linea(tmp_path): ...   # "a\nb" -> una sola línea con "a ⏎ b"

def test_purga_por_fecha_del_nombre(tmp_path):
    for n in ("script-emision-2026-11-01.log", "script-emision-2026-12-01.log", "otro-2020-01-01.log", "notas.txt"):
        (tmp_path / n).write_text("x")
    assert purgar_logs(tmp_path, 30, date(2026, 12, 14)) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["notas.txt", "otro-2020-01-01.log", "script-emision-2026-12-01.log"]

def test_retencion_cero_no_borra(tmp_path): ...   # purgar_logs(..., 0, ...) == 0 y el archivo sigue

def test_secretos_no_aparecen(tmp_path, capsys):
    s = Settings.from_env({**BASE, "LOG_DIR": str(tmp_path), "CLAVE_FIRMA_1790011674001": "k1"})
    lg = configurar_logging(s, "r1")
    log_evento(lg, logging.ERROR, "x", "fallo con k1 y secreta", url=s.erp_db_url)
    salida = capsys.readouterr().out + "".join(p.read_text() for p in tmp_path.glob("*.log"))
    assert "k1" not in salida and "secreta" not in salida and "***" in salida

def test_enmascarar_url():
    assert "secreta" not in enmascarar_url("oracle+oracledb://u:secreta@h:1521/?service_name=X")
```

- [ ] **Step 2: Run** `pytest tests/test_logging_setup.py -v` — FAIL.
- [ ] **Step 3: Implement** los elementos de Interfaces. `configurar_logging` limpia los handlers previos del logger `script_emision` (llamadas repetidas en tests) y pone `propagate = False`.
- [ ] **Step 4: Run** `pytest tests/test_logging_setup.py -v` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: logs diarios con formato de eventos, purga y ocultación de secretos"`

---

### Task 3: Dominio — tipos, estados, documento, ensamblado y cuadre

**Files:**
- Create: `app/domain/tipos.py`, `app/domain/estados.py`, `app/domain/documento.py`, `app/domain/ensamblado.py`, `app/domain/cuadre.py`
- Test: `tests/test_ensamblado.py`, `tests/test_cuadre.py`, `tests/test_documento.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) TipoDocumento(url: str, clave_lista: str)`; `TIPOS: dict[str, TipoDocumento]` por url con los seis de CLAUDE.md (`facturas→facturas`, `notas-credito→notas_credito`, `notas-debito→notas_debito`, `liquidaciones→liquidaciones`, `retenciones→retenciones`, `guias-remision→guias_remision`).
  - `estados.py`: `PENDIENTE, EN_PROCESO, ERROR_ENVIO`; `API_PENDIENTE="PENDIENTE"`, `API_XML_GENERADO="XML_GENERADO"`; `ESTADOS_API_ESCRIBIBLES = frozenset({"RECIBIDA","DEVUELTA","AUTORIZADO","NO AUTORIZADO"})`; `ESTADOS_CONSOLIDABLES = frozenset({"AUTORIZADO","NO AUTORIZADO"})`; `@dataclass(frozen=True) CambioEstado(pk_cliente: str, estado: str, fecha_proceso: datetime, mensaje: str | None = None, clave_acceso: str | None = None, fecha_autorizacion: datetime | None = None)`.
  - `@dataclass Documento(pk_cliente: str, ruc: str, campos: dict[str, Any], totales: dict[str, Decimal], detalles: list[dict], pagos: list[dict], info_adicional: list[dict])`; `Documento.to_payload() -> dict` = `campos` + `pk_cliente` + `estado_consolidacion="P"` + las tres listas, con `Decimal` convertidos a `float` en todo el árbol y sin claves `None`; `ruc` y `totales` no van.
  - `normalizar_valor(v: Any) -> Any`: `str` → strip (vacío → `None`), `datetime`/`date` → `"AAAA-MM-DD"`, `int`/`float` → `Decimal(str(v))`, `Decimal` igual, `None` igual.
  - `clave_pk(v: Any) -> str`: `Decimal`/`int` enteros → `str(int(v))`; texto → strip.
  - `CAMPOS_TOTALES = ("total_sin_impuestos", "total_descuento", "total_impuestos", "importe_total")`.
  - `armar_documentos(cabeceras: list[dict], detalles: list[dict], pagos: list[dict], info: list[dict]) -> list[Documento]` — filas ya con claves en minúsculas; agrupa por `clave_pk(pk_cliente)`; detalle: filas con igual (`pk`, `linea`) → una línea con `impuestos=[{codigo, codigo_porcentaje, tarifa, base_imponible, valor}]` tomados de `impuesto_*`, ordenadas por `linea`; `linea` y `pk_cliente` no van al payload; `secuencial` como texto (si llega numérico, `zfill(9)`); `info` con `valor` vacío se descarta.
  - `validar_cuadre(doc: Documento) -> list[str]` — mensajes en español, vacío si cuadra; reglas de §6.4 (sin líneas, sin pagos, línea, impuesto, totales de cabecera si vienen, Σ pagos = `importe_total` si viene).

- [ ] **Step 1: Write the failing tests**

```python
CAB = {"pk_cliente": Decimal("1520"), "ruc": "1790011674001", "ambiente": "1", "tipo_emision": "1", "cod_doc": "01",
       "estab": "001", "pto_emi": "002", "secuencial": "000000123", "fecha_emision": datetime(2026, 12, 14),
       "tipo_id_comprador": "05", "id_comprador": "0102030405", "razon_social_comprador": " María ",
       "correo_comprador": "", "propina": Decimal("0"), "importe_total": Decimal("11.50"),
       "total_sin_impuestos": Decimal("10.00"), "total_impuestos": Decimal("1.50")}
DET = [{"pk_cliente": 1520, "linea": 1, "codigo_principal": "P1", "descripcion": "Prod", "cantidad": Decimal("1"),
        "precio_unitario": Decimal("10"), "descuento": Decimal("0"), "precio_total_sin_impuestos": Decimal("10"),
        "impuesto_codigo": "2", "impuesto_codigo_porcentaje": "4", "impuesto_tarifa": Decimal("15"),
        "impuesto_base_imponible": Decimal("10"), "impuesto_valor": Decimal("1.5")}]
PAG = [{"pk_cliente": "1520", "forma_pago": "01", "total": Decimal("11.5")}]

def test_agrupa_con_claves_de_distinto_tipo():
    [d] = armar_documentos([CAB], DET, PAG, [{"pk_cliente": 1520, "nombre": "Obs", "valor": " "}])
    assert d.pk_cliente == "1520" and len(d.detalles) == 1 and len(d.pagos) == 1 and d.info_adicional == []

def test_payload():
    p = armar_documentos([CAB], DET, PAG, [])[0].to_payload()
    assert p["pk_cliente"] == "1520" and p["estado_consolidacion"] == "P"
    assert p["fecha_emision"] == "2026-12-14" and p["razon_social_comprador"] == "María"
    assert "correo_comprador" not in p and "ruc" not in p and "importe_total" not in p
    assert p["detalles"][0]["impuestos"] == [{"codigo": "2", "codigo_porcentaje": "4", "tarifa": 15.0, "base_imponible": 10.0, "valor": 1.5}]
    assert "linea" not in p["detalles"][0] and p["pagos"] == [{"forma_pago": "01", "total": 11.5}]

def test_linea_con_dos_impuestos(): ...        # dos filas misma (pk, linea) -> 1 línea, 2 impuestos
def test_secuencial_numerico_se_rellena(): ... # secuencial=Decimal("123") -> "000000123"
def test_cuadra(): assert validar_cuadre(armar_documentos([CAB], DET, PAG, [])[0]) == []
def test_linea_no_cuadra(): ...                # precio_total_sin_impuestos=9 -> mensaje que menciona "línea 1"
def test_impuesto_no_cuadra(): ...             # impuesto_base_imponible=8 -> mensaje
def test_totales_cabecera_no_cuadran(): ...    # importe_total=12 -> mensaje
def test_pagos_no_cuadran(): ...               # total pago 10 -> mensaje
def test_sin_lineas_o_sin_pagos(): ...         # cada caso -> mensaje
def test_tolerancia(): ...                     # diferencia de 0.01 cuadra, de 0.02 no
```

- [ ] **Step 2: Run** `pytest tests/test_ensamblado.py tests/test_cuadre.py tests/test_documento.py -v` — FAIL.
- [ ] **Step 3: Implement** los cinco módulos según Interfaces.
- [ ] **Step 4: Run** los mismos tests — PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: dominio de documentos, ensamblado genérico y cuadre"`

---

### Task 4: Contrato SQL y fuente de documentos

**Files:**
- Create: `app/application/ports.py` (solo `FuenteDocumentos` en esta tarea), `app/infrastructure/sql/cargador.py`, `app/infrastructure/sql/contrato.py`, `app/infrastructure/sql/fuente_sql.py`, `tests/sql_sqlite/facturas/{pendientes,detalles,pagos,info_adicional,reclamar,actualizar_estado,rucs_en_curso}.sql`
- Test: `tests/test_fuente_sql.py`, `tests/test_contrato.py`

**Interfaces:**
- Consumes: `TipoDocumento`, `TIPOS`, `CambioEstado` (Task 3).
- Produces:
  - `class FuenteDocumentos(Protocol)`: `tipos_activos() -> list[TipoDocumento]`; `pendientes(tipo, limite: int) -> list[dict]`; `detalles(tipo, pks: list[str]) -> list[dict]`; `pagos(tipo, pks) -> list[dict]`; `info_adicional(tipo, pks) -> list[dict]` (lista vacía si el archivo no existe); `reclamar(tipo, pk_cliente: str, fecha_proceso: datetime) -> bool`; `actualizar_estado(tipo, cambio: CambioEstado) -> int` (filas afectadas); `rucs_en_curso(tipo) -> list[str]`. Filas devueltas con claves en minúsculas.
  - `CargadorSql(sql_dir: Path)`: `tipos_activos() -> list[TipoDocumento]` (subcarpetas que son url de `TIPOS`; otras se ignoran); `sentencia(tipo, nombre: str) -> str | None` (texto sin espacios ni `;` finales; `None` si no existe).
  - `contrato.py`: `CONSULTAS: dict[str, frozenset[str]]` columnas obligatorias por archivo (§6.2; `pendientes` también lista sus opcionales en `OPCIONALES_PENDIENTES`); `ESCRITURAS: dict[str, frozenset[str]]` parámetros permitidos (`reclamar`: `pk_cliente, fecha_proceso`; `actualizar_estado`: `pk_cliente, estado, mensaje, clave_acceso, fecha_autorizacion, fecha_proceso`); `OBLIGATORIOS = {pendientes, detalles, pagos, reclamar, actualizar_estado, rucs_en_curso}`; `parametros_de(sql: str) -> set[str]` (quita literales `'...'` antes de buscar `:nombre`, ignora `::`); `@dataclass ResultadoValidacion(errores: list[str], advertencias: list[str])`; `validar_contrato(engine: Engine, cargador: CargadorSql) -> ResultadoValidacion`.
  - `SqlFuenteDocumentos(engine: Engine, cargador: CargadorSql)` implementa `FuenteDocumentos`; listas `:pks` con `bindparam("pks", expanding=True)` en lotes de 1000; `pendientes` usa `fetchmany(limite)`; cada escritura en su propia transacción (`engine.begin()`); `reclamar` devuelve `rowcount == 1`.

- [ ] **Step 1: Escribir el perfil de prueba** `tests/sql_sqlite/facturas/*.sql` sobre las tablas `cab`/`det` que crea el fixture (columnas con los mismos nombres que `FAC_FACTURAS_*` reducidos a lo necesario), con alias al contrato; `pagos.sql` lee de la cabecera, como el perfil Oracle.
- [ ] **Step 2: Write the failing tests**

```python
@pytest.fixture
def fuente(tmp_path):  # engine SQLite en memoria (StaticPool), crea cab/det, inserta FCA_ID 1 y 2 PENDIENTE y 3 GENERADA/AUTORIZADO
    ...
    return SqlFuenteDocumentos(engine, CargadorSql(Path("tests/sql_sqlite")))

def test_tipos_activos(fuente): assert [t.url for t in fuente.tipos_activos()] == ["facturas"]
def test_pendientes_minusculas_y_limite(fuente):
    filas = fuente.pendientes(TIPOS["facturas"], limite=1)
    assert len(filas) == 1 and "pk_cliente" in filas[0] and "secuencial" in filas[0]
def test_detalles_por_lotes(fuente, monkeypatch):
    monkeypatch.setattr(fuente_sql, "TAMANO_LOTE_IN", 1)
    assert {r["pk_cliente"] for r in fuente.detalles(TIPOS["facturas"], ["1", "2"])} == {1, 2}
def test_reclamar_una_sola_vez(fuente):
    assert fuente.reclamar(TIPOS["facturas"], "1", datetime(2026, 12, 14)) is True
    assert fuente.reclamar(TIPOS["facturas"], "1", datetime(2026, 12, 14)) is False
def test_actualizar_estado_no_pisa_clave(fuente): ...   # con clave, luego sin clave -> clave se conserva; 0 filas si pk no existe
def test_rucs_en_curso(fuente): ...
def test_info_adicional_opcional(tmp_path): ...         # perfil sin info_adicional.sql -> []

# test_contrato.py
def test_contrato_valido(fuente): assert validar_contrato(engine, cargador).errores == []
def test_falta_columna(tmp_path): ...       # copia el perfil, quita "AS secuencial" -> error que nombra pendientes.sql y secuencial
def test_falta_archivo(tmp_path): ...       # sin pagos.sql -> error
def test_parametro_desconocido(tmp_path): ...  # :otro en actualizar_estado.sql -> error
def test_columna_sobrante_es_advertencia(tmp_path): ...
def test_parametros_ignoran_literales():
    assert parametros_de("UPDATE t SET f = TO_DATE('10:20:30','HH24:MI:SS') WHERE id = :pk_cliente AND x::int = 1") == {"pk_cliente"}
def test_punto_y_coma_final(tmp_path): ...  # "SELECT 1 AS ruc;\n" -> sentencia sin ";"
def test_consulta_con_error_sql(tmp_path): ...  # tabla inexistente -> error que nombra el archivo y el mensaje de la BD, sin excepción
```

- [ ] **Step 3: Run** `pytest tests/test_fuente_sql.py tests/test_contrato.py -v` — FAIL.
- [ ] **Step 4: Implement** cargador, contrato y fuente. La validación de consultas ejecuta `SELECT * FROM (<sql>) q WHERE 1=0` (sin `AS`: Oracle no lo acepta) con `pks=["0"]` si la consulta usa `:pks`, y lee `result.keys()`. Un error de la BD al conectar o al ejecutar una consulta se informa como error de validación (archivo + mensaje de la BD), nunca como excepción.
- [ ] **Step 5: Run** los mismos tests — PASS.
- [ ] **Step 6: Commit** — `git commit -m "feat: contrato SQL genérico y fuente de documentos con SQLAlchemy"`

---

### Task 5: Cliente HTTP de la API de emisión

**Files:**
- Modify: `app/application/ports.py` (agregar puerto de la API)
- Create: `app/infrastructure/api/http_api.py`
- Test: `tests/test_http_api.py` (con `responses`)

**Interfaces:**
- Produces (en `ports.py`):
  - `class ApiError(Exception)`: `__init__(mensaje: str, status: int | None = None)`.
  - `@dataclass(frozen=True) Rechazo(pk_cliente: str | None, error: str)`; `@dataclass(frozen=True) EstadoTarea(state: str, error: str | None)` (`state` ∈ `SUCCESS`, `FAILURE`, `TIMEOUT`); `@dataclass(frozen=True) DocumentoEmitido(clave_acceso: str, pk_cliente: str | None, estado_sri: str)`.
  - `class ApiEmision(Protocol)`: `recibir(tipo, ruc: str, documentos: list[dict]) -> list[Rechazo]`; `emitir(tipo, ruc, clave_firma: str, documentos: list[dict]) -> str` (task_id); `esperar_tarea(tipo, task_id: str) -> EstadoTarea`; `consultar_emitidas(tipo, ruc) -> list[DocumentoEmitido]`; `mensaje_sri(tipo, ruc, clave_acceso) -> str | None`; `fecha_autorizacion(tipo, clave_acceso) -> datetime | None`; `consolidar(tipo, ruc, clave_acceso) -> None`.
- `HttpApiEmision(base_url: str, run_id: str, logger: logging.Logger, timeout: float, poll_segundos: float, poll_timeout: float, session: requests.Session | None = None, sleep=time.sleep, monotonic=time.monotonic, reintentos: int = 3)`; atributos `llamadas_ok: int`, `llamadas_fallidas: int`.
  - Rutas: `/api/emitidos/{tipo.url}/recibir|emitir|consultar-emitidas|consolidar` (POST JSON), `emitir/estado/{task_id}`, `listar?ruc=&clave_acceso=`, `xml?clave_acceso=` (GET). Lista del body con la clave `tipo.clave_lista`; en `consultar-emitidas` se lee `data.facturas` para todos los tipos.
  - `recibir`: `data.errors[].documento` → `Rechazo.pk_cliente` (texto o `None`), `.error`.
  - `esperar_tarea`: consulta cada `poll_segundos`; 202 sigue; `state == "SUCCESS"` → SUCCESS; `FAILURE`/500 → FAILURE con `data.error`; pasado `poll_timeout` → TIMEOUT.
  - `fecha_autorizacion`: decodifica base64 de `data.xml`, busca el elemento `fechaAutorizacion` (cualquier namespace), `datetime.fromisoformat(...).replace(tzinfo=None)`; `None` si no está.
  - `mensaje_sri`: `data.items[0].mensaje_sri` o `None`.
  - Reintentos: `ConnectionError`, `Timeout` y 5xx (excepto el 500 de `emitir/estado`) hasta `reintentos` intentos con espera `1, 2, 4` s vía `sleep`, registrando `api.reintento` WARNING; 4xx o `status: "error"` → `ApiError` sin reintento, con `error.message`; body no JSON → `ApiError`.
  - Header `X-Request-ID: f"{run_id}-{n}"` (n incremental). Log DEBUG `api.request` con método, URL, status y ms; nunca el body.

- [ ] **Step 1: Write the failing tests**

```python
def test_recibir_devuelve_rechazos(api, rsps):
    rsps.post(f"{URL}/api/emitidos/facturas/recibir", json={"status": "success", "data": {"message": "ok", "processed": 1,
              "errors": [{"documento": "1520", "error": "tarifa inválida"}]}})
    assert api.recibir(TIPOS["facturas"], RUC, [{"pk_cliente": "1520"}]) == [Rechazo("1520", "tarifa inválida")]
    assert json.loads(rsps.calls[0].request.body) == {"ruc": RUC, "facturas": [{"pk_cliente": "1520"}]}
    assert rsps.calls[0].request.headers["X-Request-ID"] == "run1-1"

def test_emitir_devuelve_task_id(api, rsps): ...           # 202 -> "t-1"
def test_esperar_tarea_hasta_success(api, rsps): ...       # 202, 202, 200 SUCCESS -> SUCCESS, sleep llamado 2 veces con 10
def test_esperar_tarea_failure(api, rsps): ...             # 500 con data.error "firma inválida" -> FAILURE
def test_esperar_tarea_timeout(api, rsps): ...             # monotonic simulado supera 900 -> TIMEOUT
def test_consultar_emitidas_lee_facturas_en_notas_credito(api, rsps): ...  # tipo notas-credito, data.facturas
def test_fecha_autorizacion_desde_xml(api, rsps):
    xml = "<autorizacion><estado>AUTORIZADO</estado><fechaAutorizacion>2026-12-14T10:00:00-05:00</fechaAutorizacion></autorizacion>"
    rsps.get(f"{URL}/api/emitidos/facturas/xml", json={"status": "success", "data": {"xml": b64(xml), "mime_type": "application/xml"}})
    assert api.fecha_autorizacion(TIPOS["facturas"], "123") == datetime(2026, 12, 14, 10, 0, 0)
def test_mensaje_sri(api, rsps): ...
def test_error_4xx_sin_reintento(api, rsps): ...           # 400 status error -> ApiError con message, 1 llamada
def test_5xx_reintenta_y_falla(api, rsps): ...             # 502 x3 -> ApiError, 3 llamadas, sleep(1), sleep(2)
def test_body_no_json(api, rsps): ...                      # 502 HTML x3 -> ApiError
def test_contadores(api, rsps): ...                        # llamadas_ok / llamadas_fallidas
```

- [ ] **Step 2: Run** `pytest tests/test_http_api.py -v` — FAIL.
- [ ] **Step 3: Implement** `HttpApiEmision` según Interfaces.
- [ ] **Step 4: Run** `pytest tests/test_http_api.py -v` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: cliente HTTP de la API de emisión con reintentos y espera de tareas"`

---

### Task 6: Caso de uso EmitirPendientes

**Files:**
- Create: `app/application/emitir.py`, `tests/fakes.py` (`FakeFuente`, `FakeApi` en memoria, reutilizados en Task 7)
- Test: `tests/test_emitir.py`

**Interfaces:**
- Consumes: `FuenteDocumentos`, `ApiEmision`, `ApiError`, `Rechazo`, `EstadoTarea` (Tasks 4–5); `armar_documentos`, `validar_cuadre`, `CambioEstado`, estados (Task 3); `log_evento` (Task 2).
- Produces:
  - `@dataclass ResumenEmision`: `leidas, reclamadas, no_cuadran, rechazadas, enviadas, devueltas_a_pendiente: int = 0`; `rucs_tocados: set[str]`; `rucs_en_vuelo: set[str]` (tarea en TIMEOUT).
  - `EmitirPendientes(fuente, api, claves_firma: dict[str, str], lote_maximo: int, lote_emision: int, max_mensaje: int, reloj: Callable[[], datetime], logger: logging.Logger)`; `.ejecutar(tipo: TipoDocumento) -> ResumenEmision`.
- Flujo exacto: §5.2 pasos 1–6. `fecha_proceso = reloj()` una vez por ejecución. Mensajes recortados a `max_mensaje`. Excepción no `ApiError` de la fuente en una escritura → `ERROR` con traza y se sigue. Eventos: `emitir.inicio`, `emitir.reclamo_fallido` (W), `emitir.no_cuadra` (W), `emitir.sin_clave_firma` (W, una vez por RUC), `emitir.recibir.rechazada` (W), `emitir.recibir.error` (E), `emitir.emitir.error` (E), `emitir.tarea.failure` (E), `emitir.tarea.timeout` (W), `emitir.lote` (I), `emitir.fin` (I con el resumen). Rechazo con `pk_cliente` `None` o desconocido → WARNING `emitir.recibir.rechazo_sin_documento` y el lote sigue.

- [ ] **Step 1: Write the failing tests** (con `FakeFuente` cargado con 3 facturas válidas de un RUC salvo que se diga otra cosa)

```python
def test_flujo_feliz():
    r = uc.ejecutar(FACT)
    assert api.recibidos == [(RUC, ["1", "2", "3"])] and api.emitidos == [(RUC, "k1", ["1", "2", "3"])]
    assert all(fuente.estado(pk) == "EN_PROCESO" for pk in "123")
    assert all(d["estado_consolidacion"] == "P" for d in api.emitidos_docs)
    assert (r.reclamadas, r.enviadas, r.rucs_tocados) == (3, 3, {RUC})

def test_reclama_antes_de_llamar_a_la_api(): ...   # FakeApi.recibir verifica que el ERP ya está EN_PROCESO
def test_reclamo_fallido_no_se_envia(): ...        # fuente.reclamar devuelve False para "2" -> no aparece en recibir
def test_no_cuadra_error_envio():
    # factura "2" con línea descuadrada -> ERROR_ENVIO con mensaje del cuadre; no se envía; 1 y 3 sí
def test_rechazo_en_recibir(): ...                 # Rechazo("2","tarifa") -> ERROR_ENVIO "tarifa"; emitir solo con 1 y 3
def test_rechazo_sin_documento_no_rompe(): ...     # Rechazo(None, "x") -> warning, 1-3 siguen
def test_sin_clave_firma_vuelve_a_pendiente(): ... # claves_firma={} -> PENDIENTE, sin llamadas a la API
def test_falla_recibir_vuelve_a_pendiente(): ...   # ApiError en recibir -> lote a PENDIENTE
def test_falla_emitir_vuelve_a_pendiente(): ...    # ApiError en emitir -> aceptadas a PENDIENTE, rechazadas siguen ERROR_ENVIO
def test_tarea_failure_queda_en_proceso(): ...     # FAILURE -> siguen EN_PROCESO, log ERROR
def test_tarea_timeout_marca_ruc_en_vuelo(): ...   # TIMEOUT -> rucs_en_vuelo == {RUC}
def test_lotes_de_emision(): ...                   # 5 facturas, lote_emision=2 -> 3 llamadas a emitir
def test_agrupa_por_ruc(): ...                     # 2 RUC -> llamadas separadas con su clave
def test_mensaje_recortado(): ...                  # error de 5000 chars, max_mensaje=4000 -> 4000
def test_otro_error_en_un_lote_no_detiene_el_siguiente(): ...
```

- [ ] **Step 2: Run** `pytest tests/test_emitir.py -v` — FAIL.
- [ ] **Step 3: Implement** `EmitirPendientes` y los fakes.
- [ ] **Step 4: Run** `pytest tests/test_emitir.py -v` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: caso de uso de emisión de pendientes"`

---

### Task 7: Caso de uso ConsolidarEmitidos

**Files:**
- Create: `app/application/consolidar.py`
- Test: `tests/test_consolidar.py`

**Interfaces:**
- Consumes: lo mismo que Task 6 y `tests/fakes.py`.
- Produces:
  - `@dataclass ResumenConsolidacion`: `revisados, actualizados, consolidados, autorizados, no_autorizados, devueltos_a_pendiente, sin_documento, errores: int = 0`.
  - `ConsolidarEmitidos(fuente, api, max_mensaje: int, reloj, logger)`; `.ejecutar(tipo: TipoDocumento, rucs_extra: set[str] = frozenset(), rucs_en_vuelo: set[str] = frozenset()) -> ResumenConsolidacion`. RUCs = `fuente.rucs_en_curso(tipo)` ∪ `rucs_extra`.
- Reglas por `estado_sri`: §5.3. Para escribir: `RECIBIDA`/`DEVUELTA` con `mensaje_sri`; `AUTORIZADO` con mensaje y `fecha_autorizacion`; `NO AUTORIZADO` con mensaje. `actualizar_estado` con 0 filas o `pk_cliente` `None` → WARNING `consolidar.sin_documento`, no se consolida. `consolidar` en la API solo tras escritura exitosa y solo para `ESTADOS_CONSOLIDABLES`. Falla al obtener mensaje o fecha → se escribe sin ese dato y WARNING. `ApiError` en `consultar_emitidas` de un RUC → ERROR y sigue con el siguiente RUC. Eventos: `consolidar.inicio`, `consolidar.estado` (I por cada cambio), `consolidar.no_autorizado` (W), `consolidar.devuelta` (W), `consolidar.reenvio` (I, API PENDIENTE → ERP PENDIENTE), `consolidar.consolidar.error` (E), `consolidar.fin` (I).

- [ ] **Step 1: Write the failing tests**

```python
def test_autorizado_escribe_y_consolida():
    api.emitidas[RUC] = [DocumentoEmitido("CA1", "1", "AUTORIZADO")]
    api.fechas["CA1"] = datetime(2026, 12, 14, 10); api.mensajes["CA1"] = None
    uc.ejecutar(FACT)
    assert fuente.cambios == [CambioEstado("1", "AUTORIZADO", AHORA, None, "CA1", datetime(2026, 12, 14, 10))]
    assert api.consolidados == [(RUC, "CA1")]

def test_consolida_despues_de_escribir(): ...    # FakeApi.consolidar verifica que el cambio ya está en la fuente
def test_no_autorizado_con_mensaje(): ...        # estado y mensaje escritos, consolidado
def test_recibida_y_devuelta_no_se_consolidan(): ...
def test_api_pendiente_vuelve_a_pendiente(): ... # CambioEstado("1","PENDIENTE",...) y no consolida
def test_api_pendiente_con_ruc_en_vuelo_no_se_toca(): ...
def test_xml_generado_no_se_escribe(): ...
def test_sin_pk_o_pk_inexistente(): ...          # actualizar_estado devuelve 0 / pk None -> no consolida, sin_documento == 1
def test_falla_consolidar_no_revierte(): ...     # ApiError en consolidar -> estado escrito, errores == 1
def test_falla_un_ruc_sigue_con_otro(): ...
def test_rucs_extra_se_suman(): ...
def test_falla_fecha_autorizacion_escribe_sin_fecha(): ...
```

- [ ] **Step 2: Run** `pytest tests/test_consolidar.py -v` — FAIL.
- [ ] **Step 3: Implement** `ConsolidarEmitidos`.
- [ ] **Step 4: Run** `pytest tests/test_consolidar.py -v` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: caso de uso de consolidación"`

---

### Task 8: CLI y composition root

**Files:**
- Create: `app/entrypoint/__init__.py`, `app/entrypoint/main.py`
- Test: `tests/test_main.py`

**Interfaces:**
- Consumes: todo lo anterior.
- Produces: `main(argv: list[str] | None = None, env: Mapping[str, str] | None = None, engine_factory=sqlalchemy.create_engine, api_factory=HttpApiEmision) -> int`; ejecutable con `python -m app.entrypoint.main <comando>`.
- Comandos (`argparse`): `emitir`, `consolidar`, `procesar` (emitir y luego consolidar con `rucs_extra=resumen.rucs_tocados`, `rucs_en_vuelo=resumen.rucs_en_vuelo`), `validar-sql` (solo valida e imprime errores y advertencias).
- Arranque: `run_id = uuid4().hex[:6]`; `Settings.from_env` → `configurar_logging`; `run.inicio` INFO con comando, URL enmascarada y `SQL_DIR`; `validar_contrato` antes de cualquier comando (errores → CRITICAL y salida 2; advertencias → WARNING); recorre `fuente.tipos_activos()`.
- Códigos de salida: `0` terminó; `2` `ConfigError`, contrato inválido o BD inaccesible al validar (`CRITICAL`); `1` si `api.llamadas_fallidas > 0 and api.llamadas_ok == 0`. `run.fin` INFO con duración y código.
- Si `ConfigError` ocurre antes de tener logging, se imprime en stderr con el formato del log.

- [ ] **Step 1: Write the failing tests** (engine SQLite con el perfil `tests/sql_sqlite` y una API falsa pasada por `api_factory`)

```python
def test_procesar_end_to_end(tmp_path): ...        # factura pendiente -> EN_PROCESO -> AUTORIZADO en la tabla, consolidada, salida 0, existe script-emision-*.log
def test_validar_sql_ok(tmp_path): ...             # salida 0, sin llamadas a la API
def test_contrato_invalido_sale_2(tmp_path): ...   # perfil sin pagos.sql -> 2 y línea CRITICAL en el log
def test_config_invalida_sale_2(capsys): ...       # sin ERP_DB_URL -> 2, mensaje en stderr
def test_api_caida_sale_1(tmp_path): ...           # todas las llamadas fallan -> 1
def test_errores_de_documentos_salen_0(tmp_path): ... # una factura rechazada -> 0
```

- [ ] **Step 2: Run** `pytest tests/test_main.py -v` — FAIL.
- [ ] **Step 3: Implement** `main`.
- [ ] **Step 4: Run** `pytest -v` (suite completa) — PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: CLI emitir/consolidar/procesar/validar-sql"`

---

### Task 9: Perfil SQL de ERP_FINAN (Oracle)

**Files:**
- Create: `sql/erp_finan_oracle/facturas/{pendientes,detalles,pagos,info_adicional,reclamar,actualizar_estado,rucs_en_curso}.sql`
- Test: `tests/test_perfil_erp_finan.py`

**Interfaces:**
- Consumes: `CargadorSql`, `CONSULTAS`, `ESCRITURAS`, `parametros_de` (Task 4).
- Contenido: §6.5, con estas precisiones:
  - `pendientes`: `WHERE FCA_ESTADO = 'GENERADA' AND FCA_ESTADO_ELECTRONICO = 'PENDIENTE' ORDER BY FCA_ID`; `TO_CHAR(FCA_FECHA_EMISION, 'YYYY-MM-DD') AS fecha_emision`; `FCA_SUBTOTAL AS total_sin_impuestos`, `FCA_DESCUENTO AS total_descuento`, `FCA_IMPUESTO AS total_impuestos`, `FCA_TOTAL AS importe_total`; `CLI_DIRECCION`, `CLI_CORREO`; `FCA_PROPINA`, `FCA_MONEDA`.
  - `detalles`: `WHERE FCA_ID IN :pks ORDER BY FCA_ID, FDE_LINEA`.
  - `pagos`: `FCA_FORMA_PAGO AS forma_pago, FCA_TOTAL AS total` de la cabecera, `WHERE FCA_ID IN :pks`.
  - `info_adicional`: `'Observacion' AS nombre, FCA_OBSERVACION AS valor` `WHERE FCA_ID IN :pks AND FCA_OBSERVACION IS NOT NULL`.
  - `reclamar`: `SET FCA_ESTADO_ELECTRONICO = 'EN_PROCESO', FCA_FECHA_ULTIMO_ENVIO = :fecha_proceso, FCA_FECHA_MODIFICACION = :fecha_proceso, FCA_USUARIO_MODIFICACION = 'SCRIPT_EMISION' WHERE FCA_ID = :pk_cliente AND FCA_ESTADO = 'GENERADA' AND FCA_ESTADO_ELECTRONICO = 'PENDIENTE'`.
  - `actualizar_estado`: `FCA_ESTADO_ELECTRONICO = :estado`, `FCA_MENSAJE_SRI = :mensaje`, `FCA_CLAVE_ACCESO = COALESCE(:clave_acceso, FCA_CLAVE_ACCESO)`, `FCA_FECHA_AUTORIZACION = COALESCE(:fecha_autorizacion, FCA_FECHA_AUTORIZACION)`, `FCA_FECHA_RESPUESTA = CASE WHEN :estado IN ('RECIBIDA','DEVUELTA','AUTORIZADO','NO AUTORIZADO') THEN :fecha_proceso ELSE FCA_FECHA_RESPUESTA END`, modificación/usuario como en `reclamar`; `WHERE FCA_ID = :pk_cliente`.
  - `rucs_en_curso`: `SELECT DISTINCT PAR_VALOR_TEXTO_RUC_EMISOR AS ruc ... WHERE FCA_ESTADO_ELECTRONICO IN ('EN_PROCESO','RECIBIDA','DEVUELTA')`.

- [ ] **Step 1: Write the failing test** — sin Oracle disponible, verificación estática:

```python
PERFIL = CargadorSql(Path("sql/erp_finan_oracle"))

def test_archivos_y_sin_punto_y_coma():
    for nombre in OBLIGATORIOS | {"info_adicional"}:
        sql = PERFIL.sentencia(TIPOS["facturas"], nombre)
        assert sql and not sql.endswith(";")

def test_alias_de_columnas_obligatorias():
    for nombre, columnas in CONSULTAS.items():
        texto = PERFIL.sentencia(TIPOS["facturas"], nombre).lower()
        for c in columnas:
            assert re.search(rf"\bas\s+{c}\b", texto), (nombre, c)

def test_parametros_permitidos():
    for nombre, permitidos in ESCRITURAS.items():
        assert parametros_de(PERFIL.sentencia(TIPOS["facturas"], nombre)) <= permitidos
```

- [ ] **Step 2: Run** `pytest tests/test_perfil_erp_finan.py -v` — FAIL.
- [ ] **Step 3: Write** los siete `.sql`.
- [ ] **Step 4: Run** `pytest tests/test_perfil_erp_finan.py -v` — PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: perfil SQL de ERP_FINAN para Oracle"`

---

### Task 10: Docker, ejemplos de configuración y documentación

**Files:**
- Create: `Dockerfile`, `.dockerignore`, `.env.example`, `crontab.example`
- Modify: `CLAUDE.md` (sección de comandos reales y estado del repo), `.gitignore` (ya tiene `logs/`, `.env`)

**Interfaces:**
- `Dockerfile`: `FROM python:3.13-slim`, `ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=America/Guayaquil`, instala `tzdata`, `requirements.txt`, copia `app/` y `sql/`, `ENV SQL_DIR=/app/sql/erp_finan_oracle LOG_DIR=/app/logs`, `VOLUME /app/logs`, `ENTRYPOINT ["python", "-m", "app.entrypoint.main"]`, `CMD ["procesar"]`.
- `.dockerignore`: `.venv`, `.env`, `logs`, `tests`, `docs`, `.git`, `__pycache__`, `.pytest_cache`.
- `.env.example`: todas las variables de §8 con comentario y valores de ejemplo (`CLAVE_FIRMA_1790011674001=`).
- `crontab.example`: `*/15 * * * * docker run --rm --env-file <RUTA_ENV> -v <RUTA_LOGS>:/app/logs --network <RED_STACK_EMISION> script-emision procesar >> <RUTA_LOGS>/cron.log 2>&1`, con la nota de que el intervalo debe superar `POLL_TIMEOUT_SEGUNDOS`, y la alternativa `--add-host=host.docker.internal:host-gateway`.
- `CLAUDE.md`: reemplazar "Estado del repositorio" por comandos reales (`pip install -r requirements-dev.txt`, `pytest`, `pytest tests/test_x.py::test_y`, `python -m app.entrypoint.main validar-sql`, `docker build -t script-emision .`, `docker run ...`) y una línea que apunte al spec para el contrato SQL.

- [ ] **Step 1: Write** los archivos.
- [ ] **Step 2: Verify build** — `docker build -t script-emision .` termina OK.
- [ ] **Step 3: Verify imagen** — `docker run --rm -e ERP_DB_URL=sqlite:// -e API_URL=http://x script-emision validar-sql; echo $?` imprime errores de contrato (tablas inexistentes en SQLite vacío) y sale `2` — prueba que la imagen arranca, lee el perfil y registra en `CRITICAL`.
- [ ] **Step 4: Run** `pytest -v` — toda la suite PASS.
- [ ] **Step 5: Commit** — `git commit -m "build: imagen Docker, ejemplos de .env y crontab, CLAUDE.md actualizado"`
