# Diseño: script-emision (ERP del cliente ⇄ API de emisión)

Fecha: 2026-12-14 · Estado: borrador para aprobación

## 1. Intención

Los ERP de los clientes generan facturas que deben emitirse electrónicamente ante el SRI. La API
`facturacion-electronica-emision` (repo hermano) ya hace todo el proceso de emisión (XML, firma, SRI, RIDE, correo),
pero no sabe nada de los ERP. Este script es el puente: toma del ERP lo pendiente, lo emite a través de la API y
devuelve al ERP el resultado (clave de acceso, estado del SRI, mensaje, fecha de autorización).

Debe servir para **cualquier base de datos y cualquier esquema de ERP** cambiando solo archivos SQL externos; el
primer cliente es Oracle (`ERP_FINAN`).

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos**
- Emitir las facturas del ERP en estado `GENERADA` + `PENDIENTE` y consolidar su resultado en el ERP.
- Un contrato de datos genérico (nombres de columnas y parámetros) que cualquier SQL puede cumplir.
- Cambiar de motor o de cliente = otra URL de conexión, otro juego de `.sql` y, si hace falta, otro driver en la
  imagen. Sin cambios de código.
- Ejecución en Docker, de una sola pasada, programada con cron.
- Diseño por tipo de comprobante como dato, para sumar notas de crédito, retenciones, etc. sin tocar el flujo.

**No-objetivos (por ahora)**
- Otros tipos de comprobante distintos de factura (el diseño los permite, no se implementan). Las notas de crédito se
  agregaron después: ver `2026-12-31-notas-credito-design.md`.
- Reintentar automáticamente las facturas en `ERROR_ENVIO` (las corrige una persona y las vuelve a `PENDIENTE`).
- Anulaciones, reenvío de correos, descarga o almacenamiento del XML/RIDE en el ERP.
- Configurar empresas, firmas o puntos de emisión en la API (se asume hecho).

**Anti-objetivos (sería un fracaso aunque "funcione")**
- Emitir dos veces la misma factura o gastar secuenciales en documentos que el SRI va a devolver por datos mal
  cuadrados.
- Marcar como consolidado en la API algo que no quedó guardado en el ERP (se pierde el resultado).
- Que el código conozca tablas o columnas de un ERP concreto.

## 3. Restricciones y hechos de la API (verificados en el código de la API)

- `POST /api/emitidos/facturas/recibir` `{"ruc", "facturas": [...]}` → `data.errors = [{"documento": pk_cliente,
  "error": "..."}]` por factura rechazada; las aceptadas quedan en la API como `PENDIENTE`. Re-recibir una factura ya
  existente la vuelve a `PENDIENTE` y regenera el XML (incluso si ya estaba autorizada): **nunca re-enviar una
  factura que la API ya procesó**.
- `POST .../emitir` `{"ruc", "clave_firma"?, "facturas"}` → 202 `task_id` (sin `clave_firma`, la API usa la clave
  guardada de la empresa). La tarea re-recibe la lista y luego crea
  XML, envía, autoriza y manda el correo para **todas** las pendientes de esa empresa. Su resultado
  (`GET emitir/estado/<task_id>`: `state` `PENDING|STARTED|RETRY|SUCCESS|FAILURE`) **no** informa errores por
  documento.
- `POST .../consultar-emitidas` `{"ruc"}` → `data.facturas = [{clave_acceso, pk_cliente, estado_sri}]` con
  consolidación pendiente (`P`), en cualquier estado SRI.
- **La API no asigna `P` por sí sola**: `estado_consolidacion` se toma del payload (la columna no tiene default). El
  script debe enviar `"estado_consolidacion": "P"` en cada documento; sin eso no aparece en `consultar-emitidas` y
  la API tampoco le envía el correo al comprador (ese paso filtra por `P`).
- `GET .../listar?ruc=&clave_acceso=` → `items[].mensaje_sri`, `estado_sri`.
- `GET .../xml?clave_acceso=` → XML autorizado; trae `fechaAutorizacion` en el sobre de autorización.
- `POST .../consolidar` `{"ruc", "clave_acceso"}` → marca `C`; deja de aparecer en `consultar-emitidas`.
- Estados SRI: `PENDIENTE → XML_GENERADO → RECIBIDA | DEVUELTA → AUTORIZADO | NO AUTORIZADO`. La API reprocesa sola
  `XML_GENERADO`, `RECIBIDA` y `DEVUELTA` cada hora; no genera XML sin la `clave_firma`.
- La empresa (RUC) debe existir en la API con su firma cargada; establecimiento y punto de emisión los crea la API.
- Los datos del emisor (direcciones, obligado a contabilidad…) salen de la configuración de la API, no del payload.
- Respuestas: `{"status": "success", "data": …}` / `{"status": "error", "error": {"code", "message"}}`.
- Oracle limita `IN (...)` a 1000 elementos.

## 4. Enfoques considerados

| Enfoque | A favor | En contra |
| --- | --- | --- |
| **A. SQL externo con alias al contrato** *(elegido)* | El código no conoce tablas; cualquier transformación cabe en el dialecto de cada motor; un cliente nuevo = archivos SQL | Quien escribe el SQL debe respetar los nombres: se valida al arrancar |
| B. Mapeo YAML columna→campo, SQL generado | No escribir SQL | No cubre joins ni formatos; el generador tendría que hablar cada dialecto |
| C. Adaptador Python por cliente | Lo más directo para el primer cliente | Cada cliente es código e imagen nuevos; contradice "cualquier BD" |

Elegido por el usuario: **A**, con un contrato genérico y el SQL en archivos aparte.

## 5. Flujo

### 5.1 Estados en el ERP (`estado` del contrato; en `ERP_FINAN`: `FCA_ESTADO_ELECTRONICO`)

```
PENDIENTE ──reclamar──► EN_PROCESO ──recibir rechaza──► ERROR_ENVIO (+ mensaje)
    ▲                       │
    │                       ├── recibir/emitir falla (red, 5xx, empresa no existe) ──► PENDIENTE
    │                       ▼
    │                 emitir aceptado → sigue EN_PROCESO
    │                       │ consolidación
    │      API PENDIENTE ───┘ (la emisión no llegó a generar XML: se vuelve a intentar)
    │                       ▼
    └────────────── RECIBIDA | DEVUELTA  (tal cual; no se consolida, se actualiza en la próxima pasada)
                    AUTORIZADO | NO AUTORIZADO  (tal cual; se consolida en la API)
```

`PENDIENTE`, `EN_PROCESO` y `ERROR_ENVIO` son valores del ERP. Los estados de la API se guardan tal cual, **salvo**
`PENDIENTE` y `XML_GENERADO` de la API, que no se escriben (el ERP sigue en `EN_PROCESO`), porque `PENDIENTE` en el
ERP significa "lista para emitir".

### 5.2 Comando `emitir`

Por cada tipo de comprobante configurado (hoy: facturas):

1. `pendientes.sql` → cabeceras pendientes (límite `LOTE_MAXIMO`, ver §8).
2. **Reclamar** cada una con `reclamar.sql` (`UPDATE … SET estado='EN_PROCESO' … WHERE pk=:pk_cliente AND
   estado='PENDIENTE'`); solo sigue la que afecta exactamente 1 fila. Esto evita doble envío si dos ejecuciones se
   cruzan y deja la marca hecha **antes** de llamar a la API. Commit.
3. Cargar las listas hijas (`detalles.sql`, `pagos.sql`, `info_adicional.sql`) en lotes de ≤ 1000 `pk_cliente`.
4. Armar el payload y **validar el cuadre** (§6.4). Las que no cuadran → `ERROR_ENVIO` con el motivo; no se envían.
5. Agrupar por `ruc`. Con `CLAVE_FIRMA_<ruc>` configurada se envía como `clave_firma`; sin ella se omite y la API
   usa la clave guardada de la empresa. Si la empresa no tiene clave guardada, `emitir` responde 400 y el lote vuelve
   a `PENDIENTE` (problema de configuración, no de datos).
6. Por RUC, en lotes de `LOTE_EMISION` (por defecto 50):
   1. `recibir` (síncrono). Cada error → `ERROR_ENVIO` con `error` como mensaje.
   2. `emitir` con las aceptadas. Si la llamada falla → las aceptadas vuelven a `PENDIENTE` (aún no hay XML en la
      API, re-recibirlas es inofensivo).
   3. Esperar la tarea consultando `emitir/estado` cada `POLL_SEGUNDOS` hasta `POLL_TIMEOUT_SEGUNDOS`. `FAILURE` o
      tiempo agotado se registran; las facturas siguen `EN_PROCESO` y la consolidación decide.

Errores de red o 5xx al llamar a la API: hasta 3 intentos con espera creciente antes de tratarlos como falla.

### 5.3 Comando `consolidar`

Por cada tipo y por cada RUC con facturas en `EN_PROCESO` o en estados no finales en el ERP (lo da
`rucs_en_curso.sql`) — más los RUC tocados por `emitir` en la misma ejecución:

1. `consultar-emitidas`. Por cada documento (`pk_cliente`, `clave_acceso`, `estado_sri`):
   - `PENDIENTE` (API): ERP → `PENDIENTE` para que la próxima pasada lo reenvíe, **solo** si no hay una tarea de
     emisión de esta misma ejecución todavía corriendo para ese RUC.
   - `XML_GENERADO`: nada (la API lo envía sola).
   - `RECIBIDA` / `DEVUELTA`: guardar estado, `clave_acceso` y `mensaje_sri` (de `listar`). No consolidar.
   - `AUTORIZADO`: guardar estado, `clave_acceso`, `mensaje_sri` y `fecha_autorizacion` (del XML). Commit en el ERP y
     **después** `consolidar` en la API.
   - `NO AUTORIZADO`: igual, sin fecha de autorización. Commit y `consolidar`.
2. Si `consolidar` falla tras el commit, la próxima pasada repite la escritura (idempotente) y reintenta.
3. Documentos de la API con `pk_cliente` vacío o que no existe en el ERP (`actualizar_estado.sql` afecta 0 filas): se
   registran como advertencia y no se consolidan.

### 5.4 Comando `procesar`

`emitir` seguido de `consolidar` en la misma ejecución. Es el que se programa en cron. Ejecuciones solapadas no
duplican envíos (paso 2 de §5.2); aun así el `crontab.example` debe espaciarlas más que `POLL_TIMEOUT_SEGUNDOS`.

## 6. Contrato genérico de datos

### 6.1 Estructura de la carpeta SQL

```
sql/<perfil>/                       ← SQL_DIR apunta aquí (montado en el contenedor)
  facturas/
    pendientes.sql                  obligatorio
    detalles.sql                    obligatorio
    pagos.sql                       obligatorio (no se usa en notas-credito)
    info_adicional.sql              opcional
    reclamar.sql                    obligatorio
    actualizar_estado.sql           obligatorio
    rucs_en_curso.sql               obligatorio
```

La subcarpeta es la `<url>` del tipo en la API (`facturas`, `notas-credito`, …). Un tipo está activo si su carpeta
existe. Cada archivo contiene **una** sentencia, sin `;` final. Las columnas se comparan sin distinguir mayúsculas
(Oracle las devuelve en mayúsculas).

### 6.2 Consultas (nombres de columna que deben devolver)

**`pendientes.sql`** — sin parámetros; una fila por documento.

| Columna | Obligatoria | Va al payload como |
| --- | --- | --- |
| `pk_cliente` | sí | `pk_cliente` (se envía como texto) |
| `ruc` | sí | `ruc` de la llamada (no va en el documento) |
| `ambiente`, `tipo_emision`, `cod_doc` | sí | igual |
| `estab`, `pto_emi`, `secuencial` | sí | igual (`secuencial` de 9 dígitos) |
| `fecha_emision` | sí | `AAAA-MM-DD` |
| `tipo_id_comprador`, `id_comprador`, `razon_social_comprador` | sí | igual |
| `direccion_comprador`, `telefono_comprador`, `correo_comprador` | no | igual |
| `propina`, `moneda`, `guia_remision` | no | igual |
| `total_sin_impuestos`, `total_descuento`, `total_impuestos`, `importe_total` | no | **no se envían**: solo para validar el cuadre |

En `notas-credito` también son obligatorias `cod_doc_modificado`, `num_doc_modificado`, `fecha_emision_doc_sustento` y
`motivo` (van al payload igual).

Cualquier otra columna se ignora con una advertencia única al arrancar.

**`detalles.sql`** — parámetro `:pks` (lista). Una fila por **línea × impuesto**: las filas con el mismo
(`pk_cliente`, `linea`) forman una línea con varios impuestos.

| Columna | Obligatoria |
| --- | --- |
| `pk_cliente`, `linea` (orden) | sí |
| `codigo_principal`, `descripcion`, `cantidad`, `precio_unitario`, `descuento`, `precio_total_sin_impuestos` | sí |
| `codigo_auxiliar` | no |
| `impuesto_codigo`, `impuesto_codigo_porcentaje`, `impuesto_tarifa`, `impuesto_base_imponible`, `impuesto_valor` | sí |

**`pagos.sql`** — `:pks`. Columnas: `pk_cliente`, `forma_pago`, `total` (obligatorias); `plazo`, `unidad_tiempo`.

**`info_adicional.sql`** — `:pks`. Columnas: `pk_cliente`, `nombre`, `valor`. Filas con `valor` vacío se descartan.

**`rucs_en_curso.sql`** — sin parámetros. Columna `ruc`: RUCs con documentos en `EN_PROCESO`, `RECIBIDA` o
`DEVUELTA`.

### 6.3 Escrituras (parámetros que reciben)

El SQL usa los que necesite; el script siempre los pasa todos.

**`reclamar.sql`** — `:pk_cliente`, `:fecha_proceso`. Debe afectar 1 fila solo si el documento sigue `PENDIENTE`.

**`actualizar_estado.sql`** — `:pk_cliente`, `:estado`, `:mensaje` (texto o nulo), `:clave_acceso` (o nulo),
`:fecha_autorizacion` (datetime o nulo), `:fecha_proceso` (datetime de la ejecución). Se usa para `ERROR_ENVIO`,
volver a `PENDIENTE` y guardar resultados. Debe ser idempotente y no pisar `clave_acceso` con nulo
(`COALESCE(:clave_acceso, columna)`).

Los textos se recortan al tamaño que indique `MAX_MENSAJE` (por defecto 4000) antes de enviarlos.

### 6.4 Normalización y validación (en el código, igual para todos los motores)

- El código agrega a cada documento `"estado_consolidacion": "P"` (no viene del SQL; ver §3).
- Tipos: `Decimal` → número, `date`/`datetime` → `AAAA-MM-DD`, textos con `strip`, nulos se omiten.
- Al arrancar: se ejecuta cada consulta envuelta para traer 0 filas (`SELECT * FROM (<sql>) q WHERE 1=0`) y se
  verifica que estén las columnas obligatorias; si falta alguna, el comando termina con error indicando archivo y
  columna. Los parámetros de las escrituras se validan contra los nombres `:param` del texto.
- Cuadre (tolerancia 0.01): por línea `cantidad × precio_unitario − descuento = precio_total_sin_impuestos`;
  `Σ impuestos de la línea` con base = `precio_total_sin_impuestos`; si vienen los totales de cabecera, que cuadren
  con la suma de líneas y que `Σ pagos = importe_total`. Documento sin líneas o sin pagos → `ERROR_ENVIO`
  (los pagos no se revisan en notas de crédito).

### 6.5 SQL del primer cliente: `sql/erp_finan_oracle/facturas/`

- `pendientes.sql`: `FAC_FACTURAS_CABECERA` con `FCA_ESTADO='GENERADA' AND FCA_ESTADO_ELECTRONICO='PENDIENTE'`,
  `FCA_ID AS pk_cliente`, `PAR_VALOR_TEXTO_RUC_EMISOR AS ruc`, `LPAD(FCA_SECUENCIAL,9,'0') AS secuencial`,
  `UDC_CODIGO_TIPO_DOCUMENTO AS cod_doc`, `NVL(FCA_TIPO_EMISION_SRI,'1')`, `CLI_*` del comprador,
  `FCA_SUBTOTAL/FCA_DESCUENTO/FCA_IMPUESTO/FCA_TOTAL` como totales de validación.
- `detalles.sql`: `FAC_FACTURAS_DETALLE`, `FDE_LINEA AS linea`, `PRD_CODIGO`, `PRD_NOMBRE`, `FDE_SUBTOTAL` como
  `precio_total_sin_impuestos` e `impuesto_base_imponible`, `FDE_CODIGO_IMPUESTO/FDE_CODIGO_PORCENTAJE/FDE_TARIFA/
  FDE_IMPUESTO`.
- `pagos.sql`: desde la cabecera, `FCA_FORMA_PAGO`, `FCA_TOTAL`.
- `info_adicional.sql`: `'Observacion'` con `FCA_OBSERVACION`.
- `reclamar.sql` / `actualizar_estado.sql`: `FCA_ESTADO_ELECTRONICO`, `FCA_FECHA_ULTIMO_ENVIO` (al reclamar),
  `FCA_CLAVE_ACCESO`, `FCA_MENSAJE_SRI`, `FCA_FECHA_AUTORIZACION`, `FCA_FECHA_RESPUESTA` (= `:fecha_proceso` al
  guardar un resultado), `FCA_FECHA_MODIFICACION`, `FCA_USUARIO_MODIFICACION = 'SCRIPT_EMISION'`.

## 7. Arquitectura

Clean Architecture como los repos hermanos; dependencias hacia adentro.

```
app/
  domain/          Documento (cabecera + líneas + pagos + info), estados del ERP, reglas de cuadre, TipoDocumento
                   (url, clave de lista)
  application/     casos de uso EmitirPendientes y ConsolidarEmitidos; puertos FuenteDocumentos (lectura/escritura
                   ERP) y ApiEmision
  infrastructure/  SqlFuenteDocumentos (SQLAlchemy text() + archivos .sql + validación del contrato),
                   HttpApiEmision (requests, reintentos, polling), configuración por entorno, logging
  entrypoint/      main.py: CLI `emitir | consolidar | procesar | validar-sql`, composition root
sql/erp_finan_oracle/facturas/*.sql
tests/
```

- `validar-sql`: solo corre la validación del contrato contra la BD (útil al montar un cliente nuevo).
- Código de salida: 0 si terminó (aunque haya documentos en `ERROR_ENVIO`), ≠ 0 si no pudo arrancar (config, SQL,
  BD inaccesible) o la API no respondió en toda la ejecución.

## 7bis. Logs

Pedido del usuario: registrar errores, advertencias y actividad en archivos `.log`, **uno por día**, pequeños, y
poder depurar los viejos.

**Archivos**
- Carpeta `LOG_DIR` (en Docker: `/app/logs`, montada como volumen del host; si no se monta, se pierden con `--rm`).
- Un archivo por día: `script-emision-AAAA-MM-DD.log`. El handler decide el nombre por la fecha de cada registro:
  si una ejecución cruza la medianoche, sigue en el archivo del día nuevo. Varias ejecuciones del mismo día agregan al
  mismo archivo (modo append, UTF-8).
- Depuración: al arrancar cada ejecución se borran los `script-emision-*.log` con más de `LOG_RETENCION_DIAS` días
  (por la fecha del nombre, no por la del sistema de archivos). `LOG_RETENCION_DIAS=0` desactiva el borrado. Un fallo
  al borrar se registra como advertencia y no detiene la ejecución.
- Además de archivo, todo sale por stdout (para `docker logs` y la redirección de cron).

**Formato** (una línea por evento; las trazas de excepción van debajo en el archivo):

```
2026-12-14 03:00:05 | ERROR   | run=7f3a9c | facturas | emitir.recibir.rechazada | ruc=1790011674001 pk_cliente=1520 | secuencial 000000123: tarifa inválida
```

Fecha y hora local (`TZ=America/Guayaquil` en la imagen), nivel, `run` (id corto de la ejecución), tipo de
comprobante, **código de evento estable** (para buscar con `grep`), contexto `clave=valor` (`ruc`, `pk_cliente`,
`clave_acceso`, `task_id`, `lote`) y mensaje.

**Niveles y qué se registra**
- `INFO`: inicio y fin de la ejecución con su resumen (leídas, reclamadas, rechazadas, enviadas, autorizadas, no
  autorizadas, consolidadas, devueltas a `PENDIENTE`, duración); inicio y fin de cada lote; cada documento que cambia
  de estado en el ERP; purga de logs (cuántos archivos borró).
- `WARNING`: documento que no cuadra, rechazado por la API (`ERROR_ENVIO`), `NO AUTORIZADO`, `DEVUELTA`; reclamo
  que afectó 0 filas; RUC sin `clave_firma`; documento de la API sin `pk_cliente` o que no existe en el ERP; tarea de
  emisión que superó el tiempo de espera; reintento HTTP; columnas sobrantes en el SQL.
- `ERROR`: falla de `recibir`/`emitir`/`consolidar` tras los reintentos; tarea `FAILURE`; error de la BD del ERP
  (con traza); falla de una escritura en el ERP.
- `CRITICAL`: la ejecución no puede seguir (configuración inválida, SQL que no cumple el contrato, BD inaccesible).
- `DEBUG` (solo con `LOG_LEVEL=DEBUG`): cada request/response a la API (método, URL, status, duración; **sin** el
  body) y cada sentencia SQL ejecutada con la cantidad de filas.

**Nunca se registra**: `clave_firma`, la contraseña de `ERP_DB_URL` (se muestra la URL enmascarada) ni el cuerpo de
los payloads.

**Trazabilidad con la API**: cada request lleva `X-Request-ID: <run>-<n>`. La API lo guarda como `referencia` en su
tabla `logs`, así que `GET /api/logs?referencia=<run>…` muestra lo que hizo la API para esa ejecución.

**Un error no tumba la ejecución**: los errores por documento, lote o RUC se registran y se sigue con el resto; solo
`CRITICAL` termina el proceso (código de salida ≠ 0).

## 8. Configuración (variables de entorno, `.env.example`)

| Variable | Uso |
| --- | --- |
| `ERP_DB_URL` | URL SQLAlchemy (`oracle+oracledb://usr:pwd@host:1521/?service_name=…`) |
| `SQL_DIR` | carpeta del perfil SQL (en la imagen: `/app/sql/<perfil>`, o montada) |
| `API_URL` | base de la API de emisión, p. ej. `http://web:5000` |
| `CLAVE_FIRMA_<RUC>` | clave de la firma de cada empresa emisora |
| `LOTE_MAXIMO` (500), `LOTE_EMISION` (50) | documentos por ejecución / por llamada a emitir |
| `POLL_SEGUNDOS` (10), `POLL_TIMEOUT_SEGUNDOS` (900) | espera de la tarea de emisión |
| `HTTP_TIMEOUT_SEGUNDOS` (60) | timeout por request |
| `MAX_MENSAJE` (4000) | recorte de mensajes al ERP |
| `LOG_LEVEL` (INFO) | nivel mínimo, en archivo y stdout |
| `LOG_DIR` (`/app/logs`) | carpeta de los `.log` diarios |
| `LOG_RETENCION_DIAS` (30) | días que se conservan los `.log`; 0 = no borrar |

## 9. Docker

`python:3.13-slim`, `requirements.txt` (SQLAlchemy 2, `oracledb` en modo thin — sin Instant Client —, `requests`).
`ENTRYPOINT ["python", "-m", "app.entrypoint.main"]`, `CMD ["procesar"]`. Secretos solo por `--env-file`. Para
otros motores se agrega el driver a `requirements.txt` (y librerías de sistema si las pide, p. ej. ODBC para SQL
Server). `crontab.example` con `docker run --rm --env-file … -v <RUTA_LOGS>:/app/logs script-emision procesar`. Conectividad con la API según
`CLAUDE.md` (red del stack o `host.docker.internal`).

## 10. Pruebas

- Unitarias: dominio (cuadre, agrupación línea × impuesto, transiciones de estado) y casos de uso con fakes de
  `FuenteDocumentos` y `ApiEmision` — incluye: rechazo en `recibir`, caída de `emitir`, API `PENDIENTE` → reintento,
  consolidar que falla después del commit, reclamo que afecta 0 filas.
- Contrato SQL: `SqlFuenteDocumentos` contra SQLite en memoria con un perfil SQL de prueba en `tests/` (mismo
  código, otro motor), incluyendo la validación de columnas faltantes.
- `HttpApiEmision` con respuestas HTTP simuladas (formato real de la API).
- Logs: nombre del archivo por fecha (incluido el cambio de día con reloj simulado), purga por retención (borra solo
  `script-emision-*.log` viejos, ignora otros archivos, retención 0 no borra), y que `clave_firma` y la contraseña de
  la URL nunca aparecen en la salida.
- Opcional, manual: `validar-sql` contra el Oracle real.

## 11. Decisiones tomadas por el diseño (para revisar)

1. Llamar a `recibir` antes de `emitir` para conocer los rechazos por documento (la tarea de `emitir` no los
   informa). Costo: la API recibe dos veces las aceptadas, lo cual es inofensivo antes de generar el XML.
2. API en `PENDIENTE` durante la consolidación → el ERP vuelve a `PENDIENTE` y se reenvía en la próxima pasada
   (cubre una `clave_firma` errónea o una tarea caída antes del XML). Si la firma sigue mal, se reintenta en cada
   pasada y queda registrado en el log.
3. Falta de `clave_firma` para un RUC no es `ERROR_ENVIO` (no es un error de los datos): el documento vuelve a
   `PENDIENTE`.
4. Validación del cuadre en el script antes de enviar.
5. `procesar` como comando de cron; `emitir` y `consolidar` también disponibles por separado.
6. Solo `AUTORIZADO` y `NO AUTORIZADO` se consolidan; `RECIBIDA`/`DEVUELTA` se actualizan pero quedan para la próxima
   pasada.

## 12. Lo que queda al implementador

Nombres internos de clases y módulos, la librería de CLI (`argparse` alcanza), el formato exacto de logs, cómo se
parsea `fechaAutorizacion` del XML (verificar el formato real que devuelve `GET xml`) y la forma de reintentos HTTP.

## 13. Enmiendas tras la revisión de la rama (2026-12-14)

Prevalecen sobre lo escrito arriba.

1. **`actualizar_estado` solo toca documentos propios** (§6.3). `consultar-emitidas` puede devolver documentos de
   otro sistema del mismo RUC con el mismo `pk_cliente`. El SQL debe:
   - si llega `:clave_acceso`, comprobar que pertenece al documento (en ERP_FINAN: RUC en las posiciones 11-23 y
     serie + secuencial en las 25-39 de la clave);
   - afectar solo documentos en `EN_PROCESO`, `RECIBIDA` o `DEVUELTA`, o que repiten exactamente el mismo estado y la
     misma clave (reintento tras un `consolidar` fallido);
   - con `:reclamado_antes_de` no nulo, afectar solo si el reclamo es anterior a esa fecha.
   Si no afecta filas, el script lo registra como `consolidar.sin_documento` y no consolida.
2. **Nuevo parámetro `:reclamado_antes_de`** en `actualizar_estado`. Solo se usa al devolver a `PENDIENTE` un
   documento que la API sigue teniendo `PENDIENTE`: `fecha_proceso − REENVIO_MINUTOS` (por defecto 180). Así una
   ejecución no reenvía lo que otra tiene todavía en la cola de Celery. Esa vuelta también lleva la clave de acceso.
3. **`emitir` no es idempotente**: solo se reintenta si no se llegó a conectar. Un 5xx o un timeout de lectura son
   ambiguos (la tarea pudo encolarse): los documentos quedan `EN_PROCESO`, el RUC se trata como "en vuelo" y decide
   la consolidación.
4. **No se consolida** un `AUTORIZADO` / `NO AUTORIZADO` si falló la consulta de la fecha de autorización o del
   mensaje del SRI: se guarda el estado y se consolida en la próxima pasada (consolidar lo sacaría de
   `consultar-emitidas` y el dato no se completaría nunca).
5. **Solo las columnas del contrato van al payload** (§6.2): las demás se ignoran de verdad. Los códigos (`estab`,
   `forma_pago`, `codigo_principal`, `id_comprador`, `valor` de info adicional…) se envían como texto aunque la
   columna sea numérica; `ambiente`, `tipo_emision`, `codigo`, `codigo_porcentaje` y `plazo` como enteros; los montos
   como números. Aun así conviene que el SQL entregue los códigos como texto con sus ceros (`LPAD`, `TO_CHAR`).
6. **Oracle**: los parámetros que pueden llegar nulos y se combinan con columnas `DATE` se castean
   (`CAST(:fecha_autorizacion AS DATE)`): un bind nulo sin tipo llega como `VARCHAR2`.
7. **Detalles corregidos después**:
   - `MAX_MENSAJE` cuenta bytes UTF-8, no caracteres: `VARCHAR2(n)` de Oracle suele medirse en bytes.
   - La validación del contrato ve los parámetros como SQLAlchemy (un `' :x'` dentro de un literal cuenta). Exige
     `:pk_cliente` fuera de comentarios. Las consultas se ejecutan tal cual, sin envolverlas, para leer sus columnas.
   - Los secretos se ocultan solo como palabra completa, y también en su forma URL-encoded.
   - Un estado de la API no previsto (p. ej. `ERROR`) se registra como advertencia y no se escribe.
   - Una línea sin impuesto no se envía: queda en `ERROR_ENVIO` por el cuadre.
