# Entorno local con Docker

Docker Compose ejecuta PostgreSQL, aplica las migraciones y arranca Flask con Gunicorn.
No se necesita instalar Python, uv ni PostgreSQL en la computadora para este recorrido.
Se requiere Docker con Compose v2, Bash y OpenSSL; en macOS se puede utilizar Docker Desktop.
OpenSSL se usa únicamente para generar la contraseña local si no existe `.env`.

## Demo reproducible para evaluación

La demo usa explícitamente `2026-12-28` como fecha de negocio, aunque la fecha real sea
enero de 2027. Así se puede evaluar con la certificación histórica incluida sin inventar
una tasa de enero. No representa operaciones actuales ni una certificación prorrogada.

```bash
bash utilidades/preparar_entorno_docker.sh
bash utilidades/demostracion_docker.sh up --build --detach --wait
bash utilidades/demostracion_docker.sh run --rm herramientas python -m utilidades.preparar_demostracion
curl --fail --silent --show-error http://127.0.0.1:8082/api/v1/salud
```

```json
{"estado":"activo","modo_demostracion":true,"fecha_negocio":"2026-12-28"}
```

- `compose.demo.yaml` activa el modo solo para la API y las herramientas.
- `demostracion_docker.sh` usa el proyecto `silk-demo`, la API en `127.0.0.1:8082` y
  PostgreSQL en `127.0.0.1:55434`; su volumen queda separado del proyecto normal `silk`.
- La fecha se configura al arrancar; el cliente no puede modificarla desde el JSON.
- Las respuestas incluyen `X-Modo-Demostracion: true` y `X-Fecha-Negocio: 2026-12-28`.
  Los logs también identifican las solicitudes de demostración.
- Las fechas contables usan la fecha de negocio; los timestamps de registro y auditoría
  conservan la fecha real. La demo trabaja con información ficticia en su base propia.

Para el resto de los comandos de esta guía, sustituir `docker compose` por
`bash utilidades/demostracion_docker.sh` y el puerto de la API por `8082`.
La instalación normal descrita después continúa en `8080` y utiliza la fecha real.

Ejemplo de simulación:

```bash
curl --fail --silent --show-error \
  --header 'Content-Type: application/json' \
  --data-binary @ejemplos/simulacion_cuota_fija.json \
  http://127.0.0.1:8082/api/v1/loans/simulate
```

La creación utiliza la fecha fija si se omite `fecha_desembolso`. Los pagos nuevos y el
extracto sin corte usan la misma fecha. Un reintento de pago conserva la respuesta
original, igual que en el modo normal. El simulador puede seguir usando la fecha que
especifique su entrada, porque no registra operaciones; si se omite, usa la fecha de negocio.

```bash
bash utilidades/demostracion_docker.sh --profile pruebas run --build --rm pruebas
bash utilidades/demostracion_docker.sh stop
```

Para usar otros puertos locales, definir `API_PORT_DEMO` y `POSTGRES_PORT_DEMO` al ejecutar
el script. No cambiar la fecha de esta demo sobre un volumen con operaciones anteriores;
los ensayos con otro período requieren su entorno y certificación correspondientes.

### Modo normal y validación

`MODO_DEMOSTRACION=false` es el valor predeterminado. En este modo se usa hoy en
`America/Bogota` y se exige una certificación para cada fecha aplicable. El error por
certificación ausente no activa el modo demo ni utiliza la última tasa conocida.

Activar `MODO_DEMOSTRACION=true` exige `FECHA_DEMOSTRACION=YYYY-MM-DD` válida.
Configurar una fecha fija sin activar el modo, o una fecha inválida, impide arrancar
la aplicación. Para operación real y la propuesta Fargate, mantener el modo desactivado
y cargar las certificaciones oficiales por sus períodos efectivos.

## Inicio desde un repositorio recién descargado

Desde la raíz del proyecto, con Docker iniciado:

```bash
bash utilidades/preparar_entorno_docker.sh
docker compose up --build --detach --wait
```

El script crea `.env` con una contraseña aleatoria y permisos restringidos. Si ya existe,
lo conserva. El archivo no se copia a la imagen ni se publica en Git.
Para configurar manualmente los valores se puede consultar `.env.example`.

El arranque espera este orden:

1. `base_datos`: PostgreSQL debe responder a su comprobación de salud.
2. `migraciones`: ejecuta `alembic upgrade head` una sola vez por arranque del servicio y termina.
3. `api`: inicia después de que las migraciones finalicen correctamente.

Que `migraciones` aparezca como `Exited (0)` es el resultado esperado. La migración no
se ejecuta dentro de cada proceso Gunicorn. Las dependencias de arranque siguen las
[condiciones de Docker Compose](https://docs.docker.com/compose/how-tos/startup-order/).

Comprobar el entorno:

```bash
docker compose ps --all
curl --fail --silent --show-error http://127.0.0.1:8080/api/v1/salud
curl --fail --silent --show-error http://127.0.0.1:8080/api/v1/disponibilidad
```

La API está en `http://127.0.0.1:8080`; PostgreSQL se publica en `127.0.0.1:55432`.
Se pueden cambiar los puertos del host mediante `API_PORT` y `POSTGRES_PORT` en `.env`.
Dentro de Compose, la API conecta a `base_datos:5432`; no usa `127.0.0.1` para encontrar
otro contenedor. El servidor de desarrollo del host puede seguir usando el puerto 8000.

## Preparar la demostración

La carga inicial es explícita y no forma parte del arranque de la aplicación:

```bash
docker compose run --rm herramientas python -m utilidades.preparar_demostracion
```

Prepara las cuentas documentadas, el cliente ficticio y la certificación de ejemplo.
Repetirla no duplica esos registros. No crea créditos ni pagos.
La certificación incluida cubre diciembre de 2026; para otra fecha se debe incorporar
una certificación oficial con su vigencia y fuente. No se extrapola la tasa del archivo.

El simulador puede probarse sin cargar datos:

```bash
curl --fail --silent --show-error \
  --header 'Content-Type: application/json' \
  --data-binary @ejemplos/simulacion_cuota_fija.json \
  http://127.0.0.1:8080/api/v1/loans/simulate
```

Las demás operaciones siguen la [documentación de la API](api.md), cambiando el puerto
del host de 8000 a 8080. Cada POST válido de creación representa otro crédito;
repetirlo no es una carga inicial idempotente.

## Pruebas dentro de Docker

```bash
docker compose --profile pruebas run --build --rm pruebas
```

La imagen de pruebas contiene pytest, Ruff y las dependencias de desarrollo. Las pruebas
usan PostgreSQL real, crean bases temporales `creditos_pruebas_*` y las eliminan al terminar.
No truncan la base de demostración. El usuario PostgreSQL local necesita poder crear
esas bases; el usuario de la imagen oficial tiene ese permiso para este entorno local.
No es una definición de los privilegios de una aplicación de producción.

Para revisar formato y estilo dentro del mismo contenedor:

```bash
docker compose --profile pruebas run --rm pruebas ruff check --no-cache .
docker compose --profile pruebas run --rm pruebas ruff format --check --no-cache .
```

El perfil no se inicia con el `docker compose up` habitual. Para ejecutarlo desde cero,
el primer comando con `--build` construye la imagen y levanta la dependencia PostgreSQL.

## Comandos de mantenimiento y reportes

```bash
docker compose run --rm herramientas alembic current
docker compose run --rm herramientas alembic check
docker compose run --rm --user "$(id -u):$(id -g)" herramientas python -m utilidades.diagnosticar_cartera
docker compose run --rm --user "$(id -u):$(id -g)" herramientas python -m utilidades.generar_informe_financiero
```

`herramientas` monta `documentacion/` y `ejercicio4/` para guardar reportes, Markdown y
CSV en el repositorio local; esos archivos no se incorporan a la imagen. Los comandos
que escriben reportes usan el UID y GID del usuario del host con `--user`, para conservar
los permisos de esos archivos también en Linux. `id` viene con macOS y Linux.
La API permanece con el usuario `10001` y sin esos volúmenes de escritura.

La reparación conserva su simulación predeterminada:

```bash
docker compose run --rm --user "$(id -u):$(id -g)" herramientas python -m utilidades.reparar_cartera \
  --actor david-maza \
  --motivo "Revisión de reparación del ejercicio 5"
```

El UUID predeterminado se lee de `documentacion/evidencias/11-credito-creado.json`.
En una instalación nueva sin esa evidencia se debe proporcionar `--credito UUID` de un
crédito creado en esa base. No se reutilizan identificadores de otra instalación.
Para aplicar, seguir el [procedimiento de reparación](../ejercicio5/respuestas.md#4-script-de-reparación-auditada).

## Logs, cambios y detención

```bash
docker compose logs --tail 50 migraciones api
docker compose up --build --detach --wait
docker compose stop
```

Después de cambiar código o dependencias se reconstruye la imagen con `--build`.
No se monta el código del host sobre la API: el contenedor ejecuta el contenido de la imagen.

Para retirar los contenedores y la red conservando los datos:

```bash
docker compose down
```

El volumen `datos_postgresql` conserva la información. `docker compose down --volumes`
elimina también ese volumen y sus datos; no se utiliza para detener una demo que se
quiera conservar. Cambiar la contraseña de `.env` no cambia la contraseña de un usuario
dentro de un volumen PostgreSQL ya inicializado.

## Archivos y decisiones del empaquetado

- **`Dockerfile`:** separa dependencias, fuentes, imagen de pruebas e imagen de ejecución.
  La imagen final usa Python 3.13, Gunicorn y el UID sin privilegios `10001`.
- **`uv.lock`:** fija las dependencias; la construcción usa `uv sync --locked`. La imagen
  de ejecución excluye herramientas de pruebas. Ver [integración oficial de uv con Docker](https://docs.astral.sh/uv/guides/integration/docker/).
- **`.dockerignore`:** excluye `.env`, Git, entornos virtuales, claves, archivos de diagramas
  y evidencias del contexto de construcción. El Dockerfile copia únicamente los directorios
  de código, SQL, migraciones y datos de ejemplo necesarios.
- **`compose.yaml`:** define servicios, conexión interna, puertos locales, comprobaciones
  de salud, volumen de PostgreSQL y perfiles opcionales.
- **`preparar_entorno_docker.sh`:** crea configuración local sin sustituir una existente.

Las imágenes base y uv se fijan por digest. La imagen incluye el bundle público de CA
RDS verificado por checksum en `/etc/ssl/certs/rds-global-bundle.pem`, que utiliza el
fragmento teórico de Fargate. PostgreSQL local no se configura con TLS por ese hecho.
Un despliegue real debe configurar `verify-full`, certificados, roles, secretos y red.
La imagen construida en esta Mac usa su arquitectura; la tarea Fargate propuesta es
X86_64 y requiere construir/publicar la imagen para `linux/amd64` antes de desplegarla.

La API utiliza sistema de archivos de solo lectura y un directorio temporal en memoria.
Gunicorn guarda su archivo de trabajo en `/dev/shm` y desactiva su control socket.
El contenedor no recibe privilegios adicionales. Compose se usa para la demostración
local; la arquitectura de producción continúa siendo ECS Fargate.
