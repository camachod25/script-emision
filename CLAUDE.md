# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Comandos

```bash
. .venv/bin/activate && pip install -r requirements-dev.txt   # Python 3.13
pytest                                                       # toda la suite (no necesita Oracle ni la API)
pytest tests/test_emitir.py::test_flujo_feliz                # una prueba
python -m app.entrypoint.main validar-sql                    # valida los .sql de SQL_DIR contra la BD (lee .env del entorno)
python -m app.entrypoint.main procesar                       # emitir + consolidar (también: emitir | consolidar)
docker build -t script-emision .
docker run --rm --env-file .env -v $PWD/logs:/app/logs script-emision validar-sql
```

Códigos de salida: `0` terminó (aunque haya documentos en `ERROR_ENVIO`), `1` ninguna llamada a la API tuvo éxito,
`2` configuración inválida, SQL que no cumple el contrato o BD inaccesible.

## Docker

El proyecto se ejecuta con Docker; mantener el `Dockerfile` (y `docker-compose.yml` si se agrega) al día con cada
dependencia, variable de entorno o comando nuevo. Seguir el patrón de `../script-sf`:

- Imagen `python:3.13-slim`, `PYTHONUNBUFFERED=1`, dependencias desde `requirements.txt`; si el driver de la BD del
  cliente necesita librerías del sistema, instalarlas en el `Dockerfile`.
- Contenedor de una sola ejecución: `ENTRYPOINT` al módulo de entrada y el subcomando como `CMD`, para correrlo con
  `docker run --rm --env-file <.env> <imagen> <subcomando>` (programado con cron en el servidor, como el
  `crontab.example` de `script-sf`).
- Configuración y secretos (conexión a la BD del cliente, URL de la API, `clave_firma`) solo por variables de entorno
  o archivos montados; nunca dentro de la imagen. Mantener un `.env.example` y un `.dockerignore` (excluir `.venv`,
  `.env`).
- Conectividad: la API de emisión publica `:5000` en el host (servicio `web` de su `docker-compose.yml`). Desde el
  contenedor no sirve `localhost`: usar la URL configurada por variable de entorno (p. ej. `host.docker.internal` con
  `--add-host=host.docker.internal:host-gateway` en Linux, o unir el contenedor a la red de Docker de ese stack y usar
  `http://web:5000`). Lo mismo aplica a la BD del cliente si corre en el host.

## Propósito

Script en Python (Clean Architecture) que integra la base de datos del **cliente** con la API
`facturacion-electronica-emision` (repo hermano en `../facturacion-electronica-emision`, Flask + Celery, SRI Ecuador):

1. **Extraer**: consultar en la BD del cliente los comprobantes pendientes de emitir.
2. **Emitir**: transformarlos al formato de la API y enviarlos al proceso de emisión.
3. **Consolidar**: recuperar los comprobantes ya emitidos/autorizados, actualizar su estado en la BD del cliente y
   marcarlos como consolidados en la API.

## Contrato con la API de emisión

La fuente de verdad es el repo hermano: `README.md`, `docs/emision-y-logs.md`, los DTO en
`src/application/emision/dtos/<tipo>/` y los payloads de ejemplo en `tests/helpers/emision_fixtures.py`
(`factura_payload`, `nota_credito_payload`, …). Consultarlos antes de construir o cambiar un payload.

- Respuestas: `{"status": "success", "data": …}` o `{"status": "error", "error": {"code", "message", …}}`.
- La empresa emisora se identifica siempre por `ruc`. La API no tiene autenticación.
- Rutas por tipo bajo `/api/emitidos/<url>/…`:

  | Tipo | `<url>` | Clave de la lista en el body |
  | --- | --- | --- |
  | Factura | `facturas` | `facturas` |
  | Nota de crédito | `notas-credito` | `notas_credito` |
  | Nota de débito | `notas-debito` | `notas_debito` |
  | Liquidación de compra | `liquidaciones` | `liquidaciones` |
  | Retención | `retenciones` | `retenciones` |
  | Guía de remisión | `guias-remision` | `guias_remision` |

- **Emitir** (asíncrono): `POST emitir` con `{"ruc", "clave_firma"?, "<clave lista>": [...]}` → 202 + `task_id`;
  seguimiento con `GET emitir/estado/<task_id>`. La API recibe, genera XML, firma, envía al SRI, autoriza y envía el
  correo. `clave_firma` sale de `CLAVE_FIRMA_<ruc>` si está configurada; si no, se omite y la API usa la clave
  guardada de la empresa (`PUT /api/empresas/<ruc>/firma` con `"guardar_clave": true`; sin ella, 400).
- **Consolidación**: `POST consultar-emitidas` con `{"ruc"}` devuelve los documentos con consolidación pendiente
  (`P`) como `{clave_acceso, pk_cliente, estado_sri}` (el campo de la lista se llama `facturas` en todos los tipos,
  por razones históricas). `pk_cliente` es la llave del documento en la BD del cliente: enviarla al emitir es lo que
  permite el cruce de vuelta. Tras actualizar la BD del cliente, `POST consolidar` con `{"ruc", "clave_acceso"}` lo
  marca `C`. Consolidar solo después de persistir en el cliente, para no perder documentos.
- Estados SRI: `PENDIENTE → XML_GENERADO → RECIBIDA | DEVUELTA → AUTORIZADO | NO AUTORIZADO` (`ANULADO` es local).
  La API reprocesa sola los atascados en `XML_GENERADO`/`RECIBIDA`/`DEVUELTA`; no consolida.
- XML y RIDE de un documento: `GET xml` / `GET ride` con `clave_acceso`.

## Arquitectura

Diseño completo en `docs/superpowers/specs/2026-12-14-script-emision-design.md` (flujo, estados, contrato SQL, logs).
Clean Architecture en `app/`, dependencias hacia adentro (`infrastructure → application → domain`):

- `domain`: `Documento`, ensamblado genérico de filas → payload (`ensamblado.py`), cuadre de montos, estados y
  `TIPOS` (los seis comprobantes como dato: url, clave de lista, `campos_extra` de cabecera y `lleva_pagos`; no hay un
  caso de uso por tipo).
- `application`: `EmitirPendientes`, `ConsolidarEmitidos`, puertos `FuenteDocumentos` y `ApiEmision`, `log_evento`.
- `infrastructure`: `sql/` (cargador, contrato, `SqlFuenteDocumentos` con SQLAlchemy `text()`), `api/http_api.py`,
  `config.py` (solo variables de entorno, ver `.env.example`), `logging_setup.py`.
- `entrypoint/main.py`: CLI y composition root.

**El código no conoce tablas de ningún ERP.** Todo acceso al ERP pasa por los `.sql` de `SQL_DIR/<url del tipo>/`
(`pendientes`, `detalles`, `pagos`, `info_adicional`, `reclamar`, `actualizar_estado`, `rucs_en_curso`), que
devuelven columnas con los nombres del contrato (`app/infrastructure/sql/contrato.py`) y reciben parámetros con
nombre. Un cliente o motor nuevo = otra carpeta en `sql/` + otra `ERP_DB_URL` (+ su driver). El perfil del primer
cliente es `sql/erp_finan_oracle/`; las pruebas usan `tests/sql_sqlite/` y `tests/sql_sqlite_notas/` sobre SQLite.

Reglas que no se deben romper:
- Notas de crédito: sin pagos ni `propina`, y solo se emiten si su factura de origen está `AUTORIZADO` en el ERP; las
  demás siguen `PENDIENTE` (ver `docs/superpowers/specs/2026-12-31-notas-credito-design.md`).
- Estados del ERP: `PENDIENTE → EN_PROCESO` (reclamado con `UPDATE ... WHERE estado = 'PENDIENTE'` **antes** de
  llamar a la API) → `ERROR_ENVIO` o el estado de la API tal cual. `PENDIENTE`/`XML_GENERADO` de la API nunca se
  escriben en el ERP.
- Se envía siempre `estado_consolidacion: "P"`; se llama a `recibir` antes de `emitir` para conocer los rechazos.
- Solo se consolidan `AUTORIZADO`/`NO AUTORIZADO`, después del commit en el ERP y solo si se obtuvieron la fecha y el
  mensaje.
- `actualizar_estado.sql` debe tocar solo documentos propios (clave de acceso del documento, estados del script,
  `:reclamado_antes_de`); ver la sección 13 del spec. `emitir` no es idempotente: un fallo ambiguo deja `EN_PROCESO`.
- En Oracle, castear los binds que pueden ser nulos frente a columnas `DATE` (`CAST(:x AS DATE)`); SQLite en las
  pruebas no detecta errores de tipos.
- Logs: `log_evento(logger, nivel, "codigo.evento", mensaje, tipo=..., **ctx)`; archivo diario
  `script-emision-AAAA-MM-DD.log` en `LOG_DIR` con purga por `LOG_RETENCION_DIAS`. Nunca registrar `clave_firma`,
  la contraseña de la BD ni bodies.
