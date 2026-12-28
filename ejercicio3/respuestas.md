# Ejercicio 3. Arquitectura AWS

## 3.1. Diagrama de producción

- [Diagrama editable en draw.io, dos páginas](../documentacion/diagramas/arquitectura_aws.drawio).
- [Arquitectura de la aplicación](../documentacion/diagramas/arquitectura_aws.png).
- [Entrega y recuperación](../documentacion/diagramas/operacion_recuperacion.png).

Es una propuesta de producción. No se despliegan recursos AWS para esta prueba; la defensa se prepara con Docker Compose localmente. Los endpoints del ejercicio 2 funcionan localmente. La autenticación, la generación de PDF, el pipeline y la infraestructura de este ejercicio son propuestas, no funcionalidades ya desplegadas.

### Red y recorrido de una solicitud

Una VPC en `us-east-2` contiene dos zonas de disponibilidad. Cada zona tiene una subred pública para el ALB, una privada para las tareas y una privada aislada para PostgreSQL: seis subredes en total.

1. El cliente llega al ALB por HTTPS 443. ACM administra el certificado del dominio. El ingreso se limita al CIDR de los clientes autorizados.
2. El ALB distribuye solicitudes entre un mínimo de dos tareas ECS Fargate, repartidas en ambas zonas. Cada tarea ejecuta Flask con Gunicorn y carece de IP pública.
3. Las tareas acceden al endpoint de escritura de RDS PostgreSQL por 5432 con TLS y verificación del certificado. RDS permanece privado y utiliza Multi-AZ.
4. El standby recibe replicación síncrona y permite conmutación por falla. No es una réplica para consultas ni sustituye a los backups.

| Grupo | Ingreso permitido | Salida necesaria |
| --- | --- | --- |
| ALB | TCP 443 desde el CIDR autorizado | TCP 8000 al grupo de la API |
| API | TCP 8000 desde el grupo del ALB | TCP 5432 al grupo RDS; TCP 443 a endpoints y S3 |
| RDS | TCP 5432 desde el grupo de la API | No necesita iniciar conexiones a Internet |

El tramo ALB–API usa HTTP dentro de la red privada. El diseño cifra cliente–ALB y API–RDS; no afirma cifrado de extremo a extremo. Si la política exige cifrar también el tramo interno, se debe añadir un target HTTPS y gestionar los certificados de los contenedores.

Fargate evita administrar servidores EC2. El servicio utilizaría balanceo entre zonas, target group de tipo `ip`, comprobación ALB `/api/v1/disponibilidad` y comprobación interna `/api/v1/salud`. El primer endpoint comprueba también la conexión a la base; el segundo verifica que el proceso responde.

### Servicios complementarios

El diagrama utiliza iconos AWS y distingue el tráfico de aplicación de las relaciones de configuración. Route 53 resuelve el dominio mediante un alias al ALB; las solicitudes HTTPS van al balanceador, no atraviesan Route 53 como un proxy. Ver [alias DNS hacia un balanceador](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/routing-to-elb-load-balancer.html).

AWS WAF se propone asociado al ALB para reglas de filtrado y límites de solicitudes. No sustituye la autenticación ni la autorización por crédito. La pasarela PSE representa una integración futura: el callback requiere autenticación del proveedor, comprobación de firma o mecanismo acordado y procesamiento idempotente. No se ha implementado un callback específico de PSE.

Los NAT Gateway de ambas zonas se muestran atenuados como una opción para llamadas salientes a API externas. No forman parte del recorrido necesario para los servicios AWS cubiertos por endpoints ni de las salidas autorizadas en el fragmento IaC actual. Incorporarlos exige definir rutas, destino permitido, controles de salida y costo; recibir un callback no requiere NAT.


- **ECR:** imagen de la aplicación fijada por digest, sin depender de una etiqueta mutable.
- **Secrets Manager:** credenciales de un usuario PostgreSQL de aplicación. El administrador de RDS se guarda en otro secreto y no se entrega a Flask.
- **S3:** reportes PDF, bucket privado, versionado, cifrado y acceso HTTPS. La descarga propuesta requiere autorización previa y una URL de corta duración. Falta implementar la generación y entrega de PDF; `BUCKET_EXTRACTOS` en la tarea anticipa esa configuración.
- **CloudWatch:** logs JSON, errores, latencia, salud del servicio, uso de CPU/memoria y métricas de RDS. SNS se propone para notificar al equipo desde las alarmas. Las alarmas requieren un canal de notificación atendido. No registrar contraseñas, documentos completos ni datos personales innecesarios.
- **EventBridge Scheduler:** propone iniciar una tarea Fargate separada para la causación diaria, incluidos fines de semana. La tarea requiere un comando de trabajo, permisos limitados para `RunTask`/`PassRole`, control de concurrencia, idempotencia por fecha y manejo de reintentos; no se programa todavía en esta entrega. El destino del Scheduler es una tarea, no una subred.
- **Endpoints privados:** ECR API, ECR DKR, Secrets Manager y CloudWatch Logs; gateway endpoint S3 para capas de imágenes y reportes. Las subredes de aplicación requieren DNS privado y rutas correspondientes. El grupo de los endpoints admite 443 desde la API. Este recorrido no necesita NAT; llamadas futuras a servicios externos exigirían revisar la conectividad.

La separación y los endpoints siguen las [dependencias de red de ECS/Fargate](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/vpc-endpoints.html).

## 3.2. Fragmento de infraestructura como código

[infraestructura.yaml](infraestructura.yaml) usa CloudFormation y contiene:

- `TareaApi`: definición ECS Fargate, imagen por digest, variables de entorno, secretos, logs y comprobación de salud.
- `BaseDatos`: PostgreSQL privado Multi-AZ, almacenamiento cifrado con KMS, backups de 35 días y protección contra eliminación.
- `GrupoBalanceador`, `GrupoAplicacion`, `GrupoBaseDatos`: ingreso por grupos de seguridad y puertos específicos; las salidas se declaran separadamente para evitar dependencias circulares.
- Un bucket privado de extractos, su política de transporte seguro y roles IAM separados para ejecución y aplicación.

**Es un fragmento, no una plantilla completa de despliegue.** Presupone una VPC, subredes privadas de dos AZ distintas, claves KMS con políticas apropiadas, endpoints, un repositorio ECR y el secreto del usuario de aplicación. No crea el ALB, ACM, Route 53, WAF, servicio ECS, Scheduler, escalamiento, alarmas/SNS ni réplica regional de backups. Los NAT aparecen solo como opción futura y tampoco se crean. Estas piezas aparecen en el diseño, pero no se ejecutan mediante este fragmento.

`CidrClientes` es obligatorio y excluye el acceso universal. Para un producto de acceso público habría que definir una política de exposición diferente, autenticación y protección de abuso; no basta con abrir el CIDR.

### Configuración de la tarea

La tarea propone inicialmente 0,5 vCPU y 1 GiB de memoria, dos procesos Gunicorn y dos hilos por proceso. Es un punto de partida que necesita mediciones. El sistema de archivos raíz es de solo lectura y el usuario tiene UID `10001`. Gunicorn usa `/dev/shm` y `--no-control-socket` para evitar escrituras incompatibles con esa restricción.

El Dockerfile local incluye `wsgi.py`, dependencias instaladas, ese usuario y la CA de RDS en `/etc/ssl/certs/rds-global-bundle.pem`. Para usarlo en Fargate todavía se debe construir para la arquitectura de la tarea y publicar la imagen en ECR con su digest. `PGSSLMODE=verify-full` y `PGSSLROOTCERT` permiten verificar la identidad del servidor. El grupo de parámetros activa `rds.force_ssl` para exigir TLS también desde PostgreSQL. Ver [TLS de PostgreSQL en RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/PostgreSQL.Concepts.General.SSL.html).

La extracción de `username` y `password` del secreto requiere Fargate Linux 1.4.0 o posterior. La rotación del secreto no cambia el entorno de tareas existentes: hay que desplegar tareas nuevas y verificar la reconexión. Ver [inyección de secretos en ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/secrets-envvar-secrets-manager.html).

El rol de ejecución descarga la imagen, inyecta el secreto y escribe logs. El rol de aplicación solo permite leer y escribir objetos bajo `extractos/` en el bucket creado. El permiso `ecr:GetAuthorizationToken` usa `Resource: '*'` porque esa operación no admite un repositorio como alcance; las operaciones de descarga sí se restringen al ARN del repositorio. Esta separación sigue los [roles de ejecución de ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_execution_IAM_role.html).

Antes de arrancar el servicio hay que crear roles PostgreSQL separados para migraciones y operación. El usuario de la API necesita únicamente los permisos de las operaciones implementadas, incluyendo los necesarios para bloqueos `SELECT FOR UPDATE`; no debe ser dueño del esquema ni superusuario. Las migraciones se ejecutan una vez mediante una tarea con permisos propios. No cargar el cliente ficticio de demostración en producción.

Las políticas `Retain` preservan RDS y S3 al eliminar o reemplazar el stack. Evitan una eliminación accidental de datos; también requieren un procedimiento explícito de retiro y control de costos.

### Validación local

[reglas.guard](reglas.guard) comprueba ocho reglas: presencia de recursos, base privada/cifrada/Multi-AZ, retención, bucket privado, tarea sin contraseña en texto, ingreso de API, ingreso de RDS y salidas restringidas.

```bash
uv tool install 'cfn-lint==1.64.0'
brew install cloudformation-guard
uv run python -m utilidades.verificar_arquitectura
```

La utilidad ejecuta `cfn-lint` y `cfn-guard`, valida las referencias del XML draw.io y guarda resultados en `documentacion/evidencias/19-*`. Estas comprobaciones detectan errores locales de esquema y las políticas expresadas; no prueban permisos efectivos, capacidad regional, conectividad, despliegue ni tiempos de recuperación. No contactan una cuenta AWS. También se comprobó que Guard rechaza tres fallas introducidas en una copia temporal: RDS público, bloqueo público S3 desactivado y contraseña en texto. El resultado está en `documentacion/evidencias/19-control-negativo.txt`.

## 3.3. Respuestas de operación

### ¿Cómo sería el pipeline CI/CD?

Se propone GitHub Actions porque el código está en GitHub. El pipeline todavía no está creado.

1. **Pull request:** revisión, `uv sync --locked`, Ruff y pytest. Las pruebas de integración usan PostgreSQL temporal; Alembic debe poder aplicar las migraciones y el modelo debe coincidir con el esquema.
2. **Imagen:** construir una sola imagen, analizar vulnerabilidades, generar inventario de paquetes y publicar en ECR con digest inmutable. No copiar `.env`, referencias externas ni datos de desarrollo.
3. **Staging:** ejecutar migraciones en una tarea única dentro de la red privada, desplegar la imagen y probar los cuatro endpoints con datos ficticios. Verificar rechazo de entradas, idempotencia de pagos y consistencia del extracto.
4. **Producción:** aprobación manual y promoción del mismo digest. Esperar salud de tareas y ALB; comparar errores, latencia y métricas de negocio. Si falla, recuperar la versión anterior compatible de la aplicación.
5. **Base de datos:** cambios compatibles mediante expansión y posterior retiro de estructuras. Un rollback de aplicación no debe ejecutar automáticamente un downgrade que elimine información financiera.

GitHub obtiene credenciales temporales con OIDC. El rol restringe audiencia, repositorio y entorno exactos; staging y producción tienen permisos separados. No se guardan claves AWS permanentes en GitHub. Ver [federación OIDC en IAM](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html).

### ¿Cómo garantizar RPO menor a una hora y RTO menor a cuatro horas?

**Son objetivos que se deben comprobar mediante restauraciones; el diseño por sí solo no los garantiza.** Multi-AZ cubre fallas de infraestructura, pero no evita que un error lógico se replique.

- Backups automatizados RDS con retención de 35 días y recuperación a un punto en el tiempo. RDS envía logs de transacciones aproximadamente cada cinco minutos; la referencia operativa es `LatestRestorableTime`, no solo esa frecuencia. Ver [recuperación PITR](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_PIT.html).
- Para pérdida regional, replicar backups automatizados de la instancia de Ohio a Oregon. Se copian snapshots y logs de forma asíncrona. PostgreSQL Multi-AZ con **DB instance** admite esta opción; no confundir con un Multi-AZ DB cluster. Ver [replicación de backups automatizados](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ReplicateBackups.html).
- Medir el rezago de `LatestRestorableTime` en origen y destino; alertar a los 15 minutos para intervenir antes del límite de una hora. Un backup diario aislado no cumple el RPO pedido.
- Mantener red, claves, permisos, parámetros y procedimiento preparados en la región de recuperación. La restauración crea otra instancia: revisar grupos de seguridad, TLS, endpoint, secreto y despliegue de la aplicación.

Presupuesto de recuperación:

| Actividad | Objetivo |
| --- | ---: |
| Detectar y declarar el incidente | 15 min |
| Restaurar PostgreSQL | 90 min |
| Ajustar endpoint, secretos y tareas | 30 min |
| Conciliar saldos y validar los flujos | 45 min |
| Reabrir y observar | 30 min |
| **Total** | **210 min < 240 min** |

Realizar simulacros trimestrales y después de cambios importantes, con tamaño representativo y validación de rendimiento posterior a restaurar. Registrar pérdida efectiva y tiempo hasta servicio utilizable. Si no se cumple el presupuesto, aumentar capacidad o preparar una estrategia de recuperación más rápida y volver a medir.

Antes de habilitar la base restaurada se deben aislar los escritores anteriores para impedir dos bases activas. Validar créditos, aplicaciones de pagos, asientos balanceados y referencias idempotentes; conciliar contra el proveedor de pagos antes de reanudar operaciones. Los PDF pueden recuperarse por versiones S3 o regenerarse desde la información contable.

Este objetivo considera falla de zona, región y errores recuperables dentro de la retención. La pérdida o compromiso de toda la cuenta requiere además copias aisladas entre cuentas, controles de inmutabilidad y un objetivo de recuperación específico; no se atribuye a ese escenario el mismo RPO sin probarlo.

### ¿Cómo escalar ante diez veces más transacciones?

Primero medir latencia, bloqueos y conexiones con una carga representativa. El plan es escalar tareas Fargate por CPU y solicitudes por target, manteniendo dos como mínimo. Un máximo inicial de veinte tareas sería una hipótesis para probar, no una promesa de diez veces el rendimiento.

El límite importante es PostgreSQL. Con dos procesos por tarea, el pool por defecto puede permitir hasta quince conexiones por proceso: veinte tareas podrían abrir seiscientas conexiones, y más durante un despliegue. Antes de escalar hay que configurar explícitamente `SQLALCHEMY_ENGINE_OPTIONS`, por ejemplo `pool_size=2`, `max_overflow=0`, y ajustar el resultado con mediciones. Esa configuración de producción **aún no está aplicada en el código**.

Con esos valores propuestos: `20 tareas × 2 procesos × 2 conexiones = 80` conexiones; un despliegue que duplique tareas puede alcanzar 160, más migraciones, trabajos y margen administrativo. El máximo del servicio y el porcentaje de despliegue deben respetar el presupuesto real de conexiones de RDS. RDS Proxy es una opción si las mediciones muestran beneficio; no elimina el costo de transacciones largas ni bloqueos.

Revisar índices y consultas con planes reales; aumentar capacidad RDS antes de saturación y separar reportes pesados del camino del pago. El standby Multi-AZ no distribuye lecturas. Una réplica de lectura sería una incorporación distinta, con rezago, inapropiada para confirmar un pago o un saldo que exige lectura inmediata.

Las operaciones sobre el mismo cliente o crédito conservan su serialización para evitar carreras. Más tareas permiten atender créditos distintos, pero no eliminan ese requisito. Mantener transacciones cortas, referencias únicas e idempotencia. La causación diaria actual debe evaluarse con historiales largos; para mayor volumen conviene procesamiento incremental con puntos de control e idempotencia por fecha, conservando las reglas financieras y pruebas de conciliación.

### ¿Cómo proteger datos financieros y mantener trazabilidad?

- **Identidad:** antes de exponer el servicio, implementar OIDC/Cognito o un proveedor equivalente, validación de emisor/audiencia/expiración y autorización por cliente y crédito. MFA para operadores y separación entre operación, administración y auditoría. La API actual carece de esa autenticación y no debe publicarse con datos reales.
- **Cifrado:** TLS externo y hacia PostgreSQL; KMS en RDS, cifrado S3, secretos separados y rotación controlada. El tramo interno HTTP es una decisión explícita que debe revisarse según la política requerida.
- **Permisos:** roles IAM por tarea y entorno; acceso S3 limitado al prefijo de extractos. Usuarios de base separados, sin permisos del administrador en Flask. Migraciones y cambios de permisos mediante un flujo revisado.
- **Auditoría:** el sistema guarda hechos y respuestas de pagos para evitar duplicación, protege asientos confirmados y exige partida doble. Sus restricciones no vuelven imposible una intervención del dueño o superusuario de PostgreSQL. Para producción, limitar esos accesos y exportar evidencia a almacenamiento con retención e inmutabilidad adecuadas. CloudTrail registra actividad administrativa de AWS; no sustituye al libro contable.
- **Monitoreo:** alarmar por errores, latencia, tareas no saludables, memoria, espacio libre, conexiones, bloqueos, fallas de backups y rezago de recuperación. También controlar desbalances, pagos no conciliados y operaciones rechazadas anómalas.
- **Privacidad:** minimizar datos, definir finalidad, acceso, conservación y eliminación autorizada; revisar tratamiento de datos financieros, transferencias internacionales y ubicación de la información con el responsable legal. La retención de logs de 90 días en el ejemplo es operativa, no una afirmación de cumplimiento normativo. El diseño técnico no constituye una certificación legal.

## Alcance de esta entrega

Se entrega el diseño, el fragmento IaC y su validación local. Quedan fuera del fragmento el despliegue completo, la implementación de identidad/PDF, el pipeline ejecutable y las pruebas reales de recuperación. Ninguna credencial ni identificador de una cuenta real es necesario para revisar estos archivos.
