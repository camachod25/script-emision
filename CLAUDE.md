# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Estado del repositorio

Proyecto nuevo: por ahora solo existe `.venv` (Python 3.13), sin código, dependencias, pruebas ni archivos de Docker.
Al agregar `requirements.txt`, `Dockerfile`, comandos de ejecución o pruebas, documentarlos en este archivo.

```bash
. .venv/bin/activate     # desarrollo local y pruebas
```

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

- **Emitir** (asíncrono): `POST emitir` con `{"ruc", "clave_firma", "<clave lista>": [...]}` → 202 + `task_id`;
  seguimiento con `GET emitir/estado/<task_id>`. La API recibe, genera XML, firma, envía al SRI, autoriza y envía el
  correo. La clave de la firma solo la tiene quien llama: la API no la guarda.
- **Consolidación**: `POST consultar-emitidas` con `{"ruc"}` devuelve los documentos con consolidación pendiente
  (`P`) como `{clave_acceso, pk_cliente, estado_sri}` (el campo de la lista se llama `facturas` en todos los tipos,
  por razones históricas). `pk_cliente` es la llave del documento en la BD del cliente: enviarla al emitir es lo que
  permite el cruce de vuelta. Tras actualizar la BD del cliente, `POST consolidar` con `{"ruc", "clave_acceso"}` lo
  marca `C`. Consolidar solo después de persistir en el cliente, para no perder documentos.
- Estados SRI: `PENDIENTE → XML_GENERADO → RECIBIDA | DEVUELTA → AUTORIZADO | NO AUTORIZADO` (`ANULADO` es local).
  La API reprocesa sola los atascados en `XML_GENERADO`/`RECIBIDA`/`DEVUELTA`; no consolida.
- XML y RIDE de un documento: `GET xml` / `GET ride` con `clave_acceso`.

## Arquitectura esperada

Seguir la misma Clean Architecture de los repos hermanos (`../facturacion-electronica-emision`, `../script-sf`):
dependencias hacia adentro (`infrastructure → application → domain`).

- `domain`: entidades del documento del cliente y estados; sin dependencias externas.
- `application`: casos de uso (extraer y emitir, consolidar) y puertos (repositorio de la BD del cliente, cliente de
  la API de emisión).
- `infrastructure`: adaptadores concretos (driver de la BD del cliente, cliente HTTP, configuración, logging).
- Punto de entrada / composition root que arma las dependencias desde la configuración.

Los seis tipos de comprobante comparten flujo: modelar el tipo como dato (URL + clave de lista), no como un caso de
uso por tipo.
