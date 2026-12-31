# Notas de crédito Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Emitir y consolidar las notas de crédito del ERP con el mismo flujo que las facturas.

**Architecture:** `TipoDocumento` declara los campos extra de cabecera y si el tipo lleva pagos; contrato, ensamblado,
cuadre y fuente SQL lo consultan. El acceso al ERP es una carpeta nueva `sql/erp_finan_oracle/notas-credito/`.

**Tech Stack:** Python 3.13, SQLAlchemy, pytest, SQLite (pruebas), Oracle (producción).

**Spec:** `docs/superpowers/specs/2026-12-31-notas-credito-design.md`

## Global Constraints

- El comportamiento de `facturas` no cambia: las pruebas existentes pasan sin modificarse.
- Campos extra de `notas-credito`: `cod_doc_modificado`, `num_doc_modificado`, `fecha_emision_doc_sustento`, `motivo`.
- `notas-credito` no exige, lee ni envía pagos; el perfil Oracle no selecciona `propina`.
- `pendientes` exige que la factura `FCA_ID_ORIGEN` tenga `FCA_ESTADO_ELECTRONICO = 'AUTORIZADO'`.
- Binds que pueden ser nulos frente a columnas `DATE` de Oracle: `CAST(:x AS DATE)`.
- Python fuera de los `.sql` no nombra tablas ni columnas del ERP.

## Review Focus

- Nota con factura de origen sin autorizar: sigue `PENDIENTE`, sin reclamo ni envío (Task 2).
- Nota y factura con el mismo `pk_cliente`: procesar la nota no toca la factura (Task 2).
- Clave de acceso devuelta por la API con otra serie: no se escribe ni se consolida (Task 2).
- `validar-sql` con un perfil de notas sin `motivo`: error que nombra archivo y columna (Task 1).
- Dirección del comprador de más de 300 caracteres: se recorta en el SQL (Task 3).

---

### Task 1: Diferencias por tipo en el código

**Files:**
- Modify: `app/domain/tipos.py`, `app/domain/documento.py`, `app/domain/ensamblado.py`, `app/domain/cuadre.py`,
  `app/infrastructure/sql/contrato.py`, `app/infrastructure/sql/fuente_sql.py`, `app/application/emitir.py`
- Create: `tests/sql_sqlite_notas/notas-credito/{pendientes,detalles,info_adicional,reclamar,actualizar_estado,rucs_en_curso}.sql`
- Modify: `tests/sql_fixtures.py`
- Test: `tests/test_notas_credito.py`

**Interfaces:**
- Produces:
  - `TipoDocumento(url: str, clave_lista: str, campos_extra: frozenset[str] = frozenset(), lleva_pagos: bool = True)`
  - `Documento.lleva_pagos: bool = True`; con `False`, `to_payload()` omite `pagos` y `validar_cuadre` no los revisa.
  - `armar_documentos(cabeceras, detalles, pagos, info, tipo: TipoDocumento = TIPOS["facturas"])`
  - `contrato.consultas_de(tipo) -> dict[str, frozenset[str]]`: `CONSULTAS` con `campos_extra` sumados a `pendientes`
    y sin `pagos` si el tipo no los lleva.
  - `contrato.obligatorios_de(tipo) -> frozenset[str]`: `OBLIGATORIOS`, sin `pagos` si el tipo no los lleva.
  - `tests.sql_fixtures`: `PERFIL_NOTAS`, `insertar_nota(cx, pk, factura, estado="PENDIENTE")`, `fila_nota(engine, pk)`.

- [ ] **Step 1: Perfil y tablas de prueba.** Agregar a `ESQUEMA` `nc_cab` (columnas de `cab` sin `FORMA_PAGO`, con
  `NCC_ID` como PK, `FCA_ID_ORIGEN`, `NUM_DOC_MOD`, `FECHA_DOC_MOD`, `MOTIVO`) y `nc_det` (como `det`, con `NCC_ID`).
  Los `.sql` siguen los de `tests/sql_sqlite/facturas/`, con `'04' AS cod_doc`, `'01' AS cod_doc_modificado` y
  `JOIN cab` por `FCA_ID_ORIGEN` con `ESTADO_ELECTRONICO = 'AUTORIZADO'`. `insertar_nota` usa los montos de
  `insertar_factura`, `NUM_DOC_MOD = '001-002-000000003'`, `FECHA_DOC_MOD = '2026-12-14'`, `MOTIVO = 'Devolución'`.

- [ ] **Step 2: Pruebas que fallan** en `tests/test_notas_credito.py`

```python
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
```

- [ ] **Step 3:** `pytest tests/test_notas_credito.py -q` → FAIL (`armar_documentos` no acepta `tipo`).
- [ ] **Step 4: Implementar** las interfaces de arriba. `validar_contrato` y `_validar_consulta` usan
  `obligatorios_de(tipo)` y `consultas_de(tipo)`; `SqlFuenteDocumentos.pagos` devuelve `[]` si `not tipo.lleva_pagos`;
  `EmitirPendientes._armar` pasa `self._tipo` a `armar_documentos`.
- [ ] **Step 5:** `pytest -q` → toda la suite pasa.
- [ ] **Step 6: Commit** `feat: campos propios y pagos opcionales por tipo de comprobante`

### Task 2: Flujo completo de una nota

**Files:**
- Test: `tests/test_main_notas_credito.py`

**Interfaces:**
- Consumes: `PERFIL_NOTAS`, `insertar_nota`, `fila_nota` (Task 1); `entorno` y `correr` de `tests.test_main`.

- [ ] **Step 1: Pruebas** con SQLite en archivo, como la fixture `engine` de `tests/test_main.py`. La base tiene la
  factura 1 `AUTORIZADO`, la factura 2 `PENDIENTE`, la nota 1 → factura 1 y la nota 2 → factura 2.

```python
def test_procesar_nota(tmp_path, engine):
    api = FakeApi()
    api.emitidas[RUC] = [DocumentoEmitido(clave(1), "1", "AUTORIZADO")]
    antes = fila(engine, 1)
    codigo, _ = correr(["procesar"], entorno(tmp_path, PERFIL_NOTAS), engine, api)
    assert codigo == 0 and api.emitidos == [(RUC, "k1", ["1"])]
    assert fila_nota(engine, 1)["ESTADO_ELECTRONICO"] == "AUTORIZADO"
    assert api.consolidados == [(RUC, clave(1))]
    assert fila(engine, 1) == antes                                  # misma pk, la factura no se toca
    assert fila_nota(engine, 2)["ESTADO_ELECTRONICO"] == "PENDIENTE"  # factura de origen sin autorizar
    assert fila_nota(engine, 2)["FECHA_ULTIMO_ENVIO"] is None

def test_clave_de_otra_serie_no_se_escribe(tmp_path, engine):
    api = FakeApi()
    api.emitidas[RUC] = [DocumentoEmitido(clave(1, pto="009"), "1", "AUTORIZADO")]
    correr(["procesar"], entorno(tmp_path, PERFIL_NOTAS), engine, api)
    assert fila_nota(engine, 1)["ESTADO_ELECTRONICO"] == "EN_PROCESO" and api.consolidados == []
```

- [ ] **Step 2:** `pytest tests/test_main_notas_credito.py -q` → PASS (cubre lo integrado en Task 1). Comprobar que
  detecta el filtro: quitar temporalmente el `JOIN cab` → `test_procesar_nota` falla; restaurarlo.
- [ ] **Step 3: Commit** `test: flujo completo de notas de crédito`

### Task 3: Perfil Oracle y documentación

**Files:**
- Create: `sql/erp_finan_oracle/notas-credito/{pendientes,detalles,info_adicional,reclamar,actualizar_estado,rucs_en_curso}.sql`
- Modify: `tests/test_perfil_erp_finan.py`, `CLAUDE.md`, `docs/superpowers/specs/2026-12-14-script-emision-design.md`

**Interfaces:**
- Consumes: `consultas_de(tipo)`, `obligatorios_de(tipo)` (Task 1).

- [ ] **Step 1: Pruebas que fallan.** Parametrizar por tipo (`facturas`, `notas-credito`) las pruebas de archivos, alias,
  parámetros y `:pks`, usando `consultas_de` y `obligatorios_de`, y agregar:

```python
def test_notas_credito_pendientes():
    sql = PERFIL.sentencia(NC, "pendientes")
    assert "f.FCA_ID = c.FCA_ID_ORIGEN" in sql and "f.FCA_ESTADO_ELECTRONICO = 'AUTORIZADO'" in sql
    assert "c.NCC_ESTADO = 'GENERADA'" in sql and "c.NCC_ESTADO_ELECTRONICO = 'PENDIENTE'" in sql
    assert "SUBSTR(c.NCC_DIRECCION_COMPRADOR, 1, 300)" in sql and "propina" not in sql.lower()

def test_notas_credito_escrituras():
    reclamar, sql = PERFIL.sentencia(NC, "reclamar"), PERFIL.sentencia(NC, "actualizar_estado")
    assert "NCC_ESTADO_ELECTRONICO = 'PENDIENTE'" in reclamar and "NCC_ESTADO = 'GENERADA'" in reclamar
    assert "CAST(:fecha_autorizacion AS DATE)" in sql
    assert "NCC_FECHA_ULTIMO_ENVIO < CAST(:reclamado_antes_de AS DATE)" in sql
    assert "SUBSTR(:clave_acceso, 11, 13)" in sql and "SUBSTR(:clave_acceso, 25, 15)" in sql
    assert "NCC_ESTADO_ELECTRONICO IN ('EN_PROCESO', 'RECIBIDA', 'DEVUELTA')" in sql
    assert "FCA_" not in sql and "FCA_" not in reclamar
```

- [ ] **Step 2:** `pytest tests/test_perfil_erp_finan.py -q` → FAIL (faltan los `.sql`).
- [ ] **Step 3: Escribir los `.sql`** a partir de los de `facturas/`, con estas correspondencias:

| Contrato | Columna |
| --- | --- |
| `pk_cliente` / `ruc` | `NCC_ID` / `NCC_RUC_EMISOR` |
| `ambiente`, `tipo_emision`, `cod_doc` | `NCC_AMBIENTE_SRI`, `NVL(NCC_TIPO_EMISION_SRI, '1')`, `NCC_CODIGO_TIPO_DOCUMENTO` |
| `estab`, `pto_emi`, `secuencial` | `NCC_ESTABLECIMIENTO`, `NCC_CODIGO_PUNTO_EMISION`, `LPAD(TO_CHAR(NCC_SECUENCIAL), 9, '0')` |
| `fecha_emision`, `fecha_emision_doc_sustento` | `TO_CHAR(…, 'YYYY-MM-DD')` de `NCC_FECHA_EMISION`, `NCC_FECHA_DOC_MODIFICADO` |
| `cod_doc_modificado`, `num_doc_modificado`, `motivo` | `NCC_CODIGO_DOC_MODIFICADO`, `NCC_NUMERO_DOC_MODIFICADO`, `NCC_MOTIVO` |
| `tipo_id_comprador`, `id_comprador` | `NCC_TIPO_IDENTIFICACION_SRI`, `NCC_NUMERO_IDENTIFICACION` |
| `razon_social_comprador`, `correo_comprador`, `moneda` | `NCC_RAZON_SOCIAL_COMPRADOR`, `NCC_CORREO_COMPRADOR`, `NCC_MONEDA` |
| totales | `NCC_SUBTOTAL`, `NCC_DESCUENTO`, `NCC_IMPUESTO`, `NCC_TOTAL` |
| detalle | `NCD_LINEA`, `NCD_CODIGO_PRODUCTO`, `NCD_NOMBRE_PRODUCTO`, `NCD_CANTIDAD`, `NCD_PRECIO_UNITARIO`, `NCD_DESCUENTO`, `NCD_SUBTOTAL` (también base imponible), `NCD_CODIGO_IMPUESTO`, `NCD_CODIGO_PORCENTAJE`, `NCD_TARIFA`, `NCD_IMPUESTO` |
| info adicional `Observacion` | `NCC_OBSERVACION` |

- [ ] **Step 4:** `pytest -q` → toda la suite pasa.
- [ ] **Step 5: Documentar** en `CLAUDE.md` y en el spec general: campos y pagos por tipo, y el filtro por factura
  autorizada.
- [ ] **Step 6: Commit** `feat: notas de crédito en el perfil erp_finan_oracle`

## Comprobación pendiente en el ERP
Con acceso a Oracle: `validar-sql` y luego emitir una nota en ambiente de pruebas (`NCC_AMBIENTE_SRI = '1'`), que es lo
único que ejercita los `UPDATE`.
