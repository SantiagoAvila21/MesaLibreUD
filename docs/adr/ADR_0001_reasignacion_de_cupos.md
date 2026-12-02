# ADR 0001 — Reasignación de cupos en la lista de espera del comedor universitario

| Campo | Valor |
|---|---|
| Estado | **Aceptado** (v1.1) — sustituye al borrador 0.1 (`ADR_0001_Reasignacion_de_cupos.docx`) |
| Fecha | 2 de diciembre de 2026 (borrador 0.1: 1 de diciembre de 2026) |
| Proyecto | Proyecto 5 · Grupo 5 · Reservas de almuerzos en el comedor universitario · Informática I |
| Autores | Santiago Avila Gomez · Santiago Sánchez Moya |
| Docente | Esteban Hernández, PhD |
| Decisión | **Alternativa A**: reasignar el cupo en la **misma transacción** que la cancelación |
| ADR relacionados | [ADR 0002 — API REST con DRF y OpenAPI](ADR_0002_api_rest_drf_openapi.md) |

**Cambios frente al borrador 0.1**

- Se corrige el equipo: dos integrantes (el borrador indicaba uno).
- Las cuatro reglas de la sección 7.3 pasan de "por confirmar" a **confirmadas** (ver §7.3).
- Se define el **contrato de la API** `/api/v1/` (§10). El borrador mostraba
  `POST /api/reservas/{id}/cancelar`, una ruta que no existía en el código.
- Los diagramas pasan a ser **código Mermaid** versionado (§9). Las imágenes se
  generan a partir de él (`docs/adr/img/`).
- Se amplía el análisis de consistencia con los datos que **sí admiten demora**
  (§11). Se añaden la estimación de costo (§13), una matriz de trazabilidad
  entre reglas y pruebas (§15) y una tabla de **previsto vs. medido** (§16).
- Se justifica no usar Kubernetes (§12.4).
- **v1.1 (Fase 6):** escenarios medibles de atributos de calidad y tabla de
  compromisos (§3.1); costo real con gp2 (§13); previsto vs. medido con los
  resultados de operación y seguridad de la Fase 5b (§16).

---

## 1. Contexto y problema

Cada turno del comedor ofrece un número limitado de almuerzos. El estudiante
solicita un cupo: si hay espacio, queda confirmado; si no, entra a una lista de
espera. Cuando alguien cancela una reserva confirmada antes del retiro, el cupo
debe pasar a la primera persona en espera. El personal registra los retiros,
cierra el turno y consulta un tablero con las entregas, las reservas pendientes
de retiro, los cupos libres y las personas en espera.

**Pregunta que resuelve este ADR:** cuando se cancela una reserva confirmada,
¿quién promueve al primero de la lista de espera y en qué momento?

Se exigen tres propiedades:

1. El estudiante siempre puede saber en qué estado está su solicitud.
2. El orden de llegada a la lista de espera se respeta, con un desempate
   determinista.
3. Un reintento, o una operación repetida, nunca asigna dos veces el mismo
   cupo ni cuenta dos veces una entrega.

**Invariante central del sistema** (debe cumplirse en todo instante):

```
entregas + reservas confirmadas pendientes de retiro ≤ cupos del turno
```

## 2. Usuarios

| Rol | Qué hace en el sistema |
|---|---|
| Administrador | Crea turnos con fecha, hora y número de almuerzos. |
| Estudiante | Solicita cupo, consulta el estado y el historial de su solicitud y cancela **su propia** reserva. Solo tiene una solicitud activa por turno y solo ve su información. |
| Personal del comedor | Registra los retiros, cierra el turno y consulta el tablero: entregas, pendientes de retiro, cupos libres, personas en espera y quién recibió cada cupo liberado. |

Para la demostración se usan estudiantes ficticios (Ana, Bruno y Camila). El
rol se maneja con grupos de Django (`Administrador`, `Estudiante`, `Personal`),
sin una tabla propia.

## 3. Restricciones

- **Equipo:** dos integrantes (Santiago Avila Gomez y Santiago Sánchez Moya)
  con tiempo acotado. Cada decisión debe ser simple de
  implementar, operar y defender.
- **Infraestructura:** sandbox de AWS Academy (Learner Lab). Las sesiones duran
  unas 3 horas, cada sandbox nuevo empieza vacío, el presupuesto es acotado y no
  se pueden crear roles IAM: se usa el `LabRole` existente.
- **Servicios no permitidos:** AWS Secrets Manager no está habilitado (§12.1).
- **Tecnología sugerida:** Django y PostgreSQL con Docker Compose en una EC2,
  con un volumen para la base de datos.
- **Consistencia:** solicitar, cancelar, reasignar, retirar y cerrar exigen
  consistencia inmediata. Nunca se pueden superar los cupos del turno.
- **Idempotencia:** repetir un retiro no suma entregas, repetir una cancelación
  no reasigna dos veces y repetir un cierre no genera eventos nuevos.
- **Entrega:** pruebas automatizadas, escalamiento medido (2 niveles de demanda
  × 2 capacidades), CI/CD, README sin credenciales y retiro de los recursos al
  terminar.

### 3.1 Atributos de calidad priorizados (escenarios medibles)

Orden de prioridad: **corrección > recuperabilidad > rendimiento > costo**. Cada
escenario tiene una medida y un resultado verificado (detalle en §16).

| # | Atributo | Estímulo y entorno | Respuesta esperada | Medida | Resultado |
|---|---|---|---|---|---|
| E1 | **Corrección (consistencia)** | Cancelaciones, solicitudes y retiros simultáneos sobre el mismo turno, incluidos reintentos, en operación normal y bajo saturación | El cupo nunca se asigna dos veces; la espera respeta el orden; repetir no tiene efecto | Violaciones de `entregas + pendientes ≤ cupos` reconstruidas evento a evento; reasignaciones duplicadas | **0 y 0**: I03–I07 con hilos; 30 ≤ 30 en 16 turnos y 571 reasignaciones a 110 op/s (Fase 5a) |
| E2 | **Rendimiento** | 40 op/s (unas 2 400/min, mezcla 80/20 lectura/escritura) durante 2 min, en la EC2 t3.small | Respuestas rápidas sin errores | p95 de lecturas y escrituras; tasa de errores | p95 **42/39 ms** < 300 ms, **0 %** errores. Capacidad máxima unas 90 op/s (Fase 5a) |
| E3 | **Recuperabilidad (disponibilidad)** | Cae una réplica web, PostgreSQL se detiene 30 s o se reinicia la EC2, en producción | El sistema avisa del problema, se recupera solo y no pierde datos confirmados | Errores 5xx vistos por Nginx; segundos sin servicio; huella de datos antes/después | Réplica: **0 errores**. BD: 503 controlado 31 s y recuperación sola. Reinicio: **29,6 s**, huella idéntica (Fase 5b) |

**Tabla de compromisos** (qué se sacrificó, a cambio de qué):

| Decisión | Favorece | Sacrifica | Por qué se acepta |
|---|---|---|---|
| Reasignar en la misma transacción (A) | E1 corrección, simplicidad | Algo de latencia en cancelar; serializa las escrituras de un mismo turno | Medido: las escrituras no son más lentas que las lecturas (39 frente a 42 ms); el límite fue la CPU (§16) |
| Una sola EC2 con Docker Compose | Costo, simplicidad, reproducibilidad en el sandbox | Disponibilidad: punto único de falla, unos 30 s sin servicio al reiniciar | Fuera del alcance de un piloto; mitigado con reinicio automático, datos en EBS y respaldo probado |
| Estado calculado, no contadores (§12.5) | E1 (no hay contadores que desincronizar) | Consultas de agregación en el tablero | Volumen pequeño, consultas indexadas |
| Logs JSON con `request_id` en lugar de trazas distribuidas | Costo y simplicidad (un solo proceso de aplicación) | No hay trazas entre servicios ni panel | Hay un solo salto (Nginx → Django) y basta para diagnosticar; registrado como deuda |
| TLS autofirmado y sin HSTS | Funciona sin dominio en el sandbox | Confianza del navegador | Riesgo residual documentado en el modelo de amenazas |

## 4. Alternativas consideradas

### 4.1 Alternativa A: misma transacción

Al cancelar una reserva confirmada, un solo `COMMIT` hace tres cosas: la marca
como cancelada, promueve al primero en espera y registra ambos eventos. Toda la
operación ocurre bajo el bloqueo de la fila del turno (`SELECT … FOR UPDATE`).
Eso serializa las operaciones de ese turno sin afectar a los demás.

### 4.2 Alternativa B: proceso de cancelaciones pendientes

La cancelación solo marca el cupo como liberado y responde. Un proceso
independiente (un worker, o `manage.py procesar_cancelaciones` ejecutado
periódicamente) toma los cupos libres y los asigna al primero en espera,
también bajo el bloqueo del turno.

### 4.3 Comparación

| Criterio | A: misma transacción | B: proceso de cancelaciones pendientes |
|---|---|---|
| **Estado que ve el estudiante** | Siempre coherente. Camila pasa de `EN_ESPERA` a `CONFIRMADA` en el mismo commit que cancela a Ana. No hay estados intermedios. | Hay una ventana en la que Ana está `CANCELADA`, Camila sigue `EN_ESPERA` y el cupo no tiene dueño. El tablero muestra "1 libre y 1 en espera" a la vez, algo que el negocio considera incoherente. |
| **Orden de espera** | Se respeta por construcción: el turno está bloqueado y la promoción usa `ORDER BY solicitada_en, id`. | Hay que protegerlo. Dentro de la ventana, una solicitud nueva vería un cupo libre y lo tomaría, saltándose a Camila, salvo que `solicitar` también consulte la cola de cancelaciones pendientes. |
| **Doble asignación ante reintentos** | La segunda cancelación lee `CANCELADA` dentro del bloqueo y termina sin cambios (200 idempotente). El bloqueo impide que dos reintentos simultáneos entren a la vez. | El worker debe ser idempotente: dos ejecuciones simultáneas, o un reintento después de un fallo parcial, podrían promover dos veces. Hace falta marcar la cancelación como "atendida" en la misma transacción que la promoción. |
| **Latencia de la cancelación** | Algo mayor: una consulta y un `UPDATE` extra en la petición. | Mínima: solo marca. |
| **Complejidad** | Baja: una función de dominio. | Alta: proceso adicional, planificación, reintentos, monitoreo del worker y pruebas de carrera. |
| **Costo en AWS Academy** | Sin recursos adicionales. | Un contenedor más (memoria en una instancia pequeña) y más superficie de falla. |
| **Falla del componente** | Si algo falla, se revierte toda la transacción y la cancelación no ocurre. | Si el worker se detiene, los cupos quedan libres y la cola congelada hasta que se recupere. |

## 5. Decisión

Se adopta la **alternativa A**: la cancelación y la reasignación ocurren en una
misma transacción, bajo el bloqueo del turno.

### 5.1 Justificación

- **La escala no justifica B.** Un turno tiene decenas o cientos de cupos. La
  promoción es una consulta indexada sobre una lista pequeña, y el trabajo
  extra de A es del orden de milisegundos.
- **La invariante es lo más importante.** Con A se garantiza por construcción
  dentro de un bloqueo. Con B habría que demostrarla bajo concurrencia.
- **Responde las tres preguntas del enunciado sin mecanismos adicionales:**
  estados siempre coherentes, orden FIFO con desempate bajo bloqueo y
  reintentos sin efecto.
- **Menor costo y riesgo operativo** para un equipo de dos personas: sin cola,
  worker ni monitoreo extra.

### 5.2 Cómo se mide la decisión

Ambas alternativas comparten la función de dominio `promover_siguiente(turno)`.
En A se invoca dentro de `cancelar_reserva()`. En B se invocaría desde
`manage.py procesar_cancelaciones`, que se implementa solo para la medición
comparativa (Fase 5a, opcional). Los resultados se registran en §16.

| Medición | Alternativa A | Alternativa B | Criterio |
|---|---|---|---|
| Latencia p95 de cancelar (ms) | Fase 5a | Fase 5a (opcional) | Menor es mejor; A debe cumplir el SLO (§16) |
| Ventana «cupo sin dueño» (ms) | 0 por diseño | Fase 5a (opcional) | Debe ser 0 |
| Violaciones de la invariante tras el ensayo | Fase 5a | Fase 5a (opcional) | Debe ser 0 |
| Reasignaciones duplicadas ante reintentos | Fase 3 (prueba de concurrencia) | — | Debe ser 0 |
| Contenedores adicionales | 0 | 1 (o comando programado) | Menor es mejor |

**Criterio de reversión:** se revisa la decisión, y el cambio se documenta en un
ADR nuevo, si se dan dos condiciones a la vez: que en el ensayo de escalamiento
la latencia p95 de cancelar en A supere el objetivo, y que la ventana medida en
B resulte aceptable.

## 6. Consecuencias

### 6.1 Positivas

- La consistencia es inmediata y verificable con una consulta SQL al final de
  cada ensayo.
- Menos componentes: Nginx, Django y PostgreSQL. Sin cola, worker ni caché.
- Menos casos de prueba de carrera y reintentos.

### 6.2 Negativas y riesgos

- El bloqueo por turno limita la concurrencia **dentro de un mismo turno**. Es
  el recurso limitante esperado en la prueba de escalamiento.
- La cancelación es algo más lenta que en B.
- Si el volumen creciera mucho, habría que reconsiderar B o particionar.
- Dos réplicas de Django comparten una sola base. Si la base o el bloqueo son
  el cuello de botella, agregar réplicas no mejora las escrituras sobre un
  mismo turno. Es un resultado válido y se documentará.

## 7. Reglas de negocio

### 7.1 Estados de una reserva

```mermaid
stateDiagram-v2
    direction LR
    [*] --> CONFIRMADA: solicitar con cupo libre
    [*] --> EN_ESPERA: solicitar sin cupo
    EN_ESPERA --> CONFIRMADA: promoción (CUPO_REASIGNADO)
    EN_ESPERA --> CANCELADA: cancelar (titular)
    EN_ESPERA --> EXPIRADA: cerrar turno
    CONFIRMADA --> CANCELADA: cancelar (titular) y promover siguiente
    CONFIRMADA --> ENTREGADA: registrar retiro (personal)
    CANCELADA --> [*]
    EXPIRADA --> [*]
    ENTREGADA --> [*]
```

| Desde | Evento | Hacia | Efecto adicional | HTTP (API) |
|---|---|---|---|---|
| (ninguno) | Solicitar, con cupo libre | `CONFIRMADA` | Eventos `SOLICITADA` y `CONFIRMADA` | 201 |
| (ninguno) | Solicitar, sin cupo | `EN_ESPERA` | Eventos `SOLICITADA` y `PUESTA_EN_ESPERA` | 201 |
| (activa) | Solicitar otra vez en el mismo turno | sin cambios | Rechazo; la respuesta incluye el id de la reserva activa | 409 |
| (ninguno) | Solicitar en turno cerrado o ya iniciado | sin cambios | Rechazo | 422 |
| `EN_ESPERA` | Cancelar (titular) | `CANCELADA` | Sin reasignación | 200 |
| `CONFIRMADA` | Cancelar (titular) | `CANCELADA` | Promueve al primero en espera, si lo hay | 200 |
| `EN_ESPERA` | Promoción | `CONFIRMADA` | Evento `CUPO_REASIGNADO` con `reserva_relacionada` = reserva cancelada | — |
| `EN_ESPERA` | Cerrar turno | `EXPIRADA` | Evento `EXPIRADA` | 200 |
| `CONFIRMADA` | Registrar retiro | `ENTREGADA` | Crea la `Entrega` (1:1) y el evento `ENTREGADA` | 200 |
| `ENTREGADA` | Cancelar | rechazado | Ya se retiró | 409 |
| `EXPIRADA` | Cancelar | rechazado | La reserva ya terminó | 409 |
| `CANCELADA` | Cancelar | sin cambios | Idempotente, sin eventos nuevos | 200 |
| `ENTREGADA` | Registrar retiro | sin cambios | Idempotente, no suma entregas | 200 |
| `EN_ESPERA` / `CANCELADA` / `EXPIRADA` | Registrar retiro | rechazado | Solo se retira una confirmada | 409 |
| cualquiera | Cancelar una reserva ajena | rechazado | No se revela que existe | 404 |

### 7.2 Orden de espera y desempate

La lista de espera se ordena por `solicitada_en` (instante de la solicitud,
`timestamptz` con resolución de microsegundos). Para solicitudes con el mismo
instante, se ordena por el `id` de la reserva, menor primero:

```sql
ORDER BY solicitada_en ASC, id ASC
```

**Por qué es un orden total y reproducible:**

1. `id` es una secuencia `BIGSERIAL` de PostgreSQL. Es única y crece con cada
   inserción.
2. Las solicitudes de un mismo turno están serializadas por el bloqueo de la
   fila del turno. Por eso la que obtiene el bloqueo primero inserta primero y
   recibe un `id` menor, y el `id` refleja el orden real de ingreso.
3. Nunca hay dos reservas con el mismo par `(solicitada_en, id)`, así que no
   quedan empates sin resolver.

Esta regla se prueba forzando el mismo `solicitada_en` en dos reservas y
verificando que se promueve la de `id` menor (`test_desempate_por_id`).

### 7.3 Reglas confirmadas (antes "pendientes de confirmar")

| Tema | Regla adoptada | Implementación prevista |
|---|---|---|
| Cierre del turno con personas en espera | Al cerrar el turno, toda reserva `EN_ESPERA` pasa a `EXPIRADA` con un evento `EXPIRADA`. El historial no se borra. Las confirmadas siguen pendientes de retiro y se pueden retirar. El cierre es idempotente. | `services.cerrar_turno()` bajo bloqueo del turno |
| Quién cancela | Solo el **estudiante titular** cancela su reserva, y solo antes del retiro. El personal no cancela; solo registra retiros y cierra el turno. | Filtro por titular en vista/API (404 si es ajena) y comprobación en el servicio |
| Volver a pedir tras cancelar | Se permite. Se crea una **reserva nueva** con `id` y `solicitada_en` nuevos y va al **final** de la fila. Se mantiene la regla de una sola solicitud activa por turno. | Índice único parcial sobre estados activos (`EN_ESPERA`, `CONFIRMADA`, `ENTREGADA`) |
| Turnos pasados o cerrados | No se aceptan solicitudes si el turno está `CERRADO` o si su fecha y hora de inicio (zona America/Bogota) ya pasaron. | Validación en `services.solicitar_cupo()` |

## 8. Modelo de datos

```mermaid
erDiagram
    USER ||--o| ESTUDIANTE : "perfil 1:1"
    TURNO ||--o{ RESERVA : tiene
    ESTUDIANTE ||--o{ RESERVA : solicita
    RESERVA ||--o| ENTREGA : "retiro 1:1"
    RESERVA ||--o{ EVENTO_RESERVA : "bitácora"
    RESERVA |o--o{ EVENTO_RESERVA : "reserva_relacionada"
    TURNO {
        bigint id PK
        date fecha
        time hora
        int cupos_totales "CHECK > 0"
        varchar estado "ABIERTO | CERRADO"
    }
    ESTUDIANTE {
        bigint id PK
        int usuario_id FK "UNIQUE"
        varchar codigo "UNIQUE"
        varchar nombre
    }
    RESERVA {
        bigint id PK "también desempate"
        bigint turno_id FK
        bigint estudiante_id FK
        varchar estado
        timestamptz solicitada_en
        timestamptz confirmada_en
    }
    ENTREGA {
        bigint id PK
        bigint reserva_id FK "UNIQUE"
        timestamptz entregada_en
        int registrada_por FK
    }
    EVENTO_RESERVA {
        bigint id PK
        bigint reserva_id FK
        varchar tipo
        timestamptz ocurrido_en
        int actor FK
        bigint reserva_relacionada FK "nullable"
    }
```

Restricciones que la **propia base de datos** hace cumplir (última línea de
defensa, aunque falle el código):

| Restricción | Garantiza |
|---|---|
| `UNIQUE(fecha, hora)` en Turno | No hay turnos duplicados |
| `CHECK (cupos_totales > 0)` | Turnos con capacidad válida |
| Índice único parcial `(turno, estudiante) WHERE estado IN (EN_ESPERA, CONFIRMADA, ENTREGADA)` | Una sola solicitud activa por estudiante y turno |
| `UNIQUE(reserva_id)` en Entrega | Imposible registrar dos entregas de la misma reserva |

### 8.1 Valores calculados, no almacenados

- **Entregados:** reservas `ENTREGADA` del turno.
- **Pendientes de retiro:** reservas `CONFIRMADA` del turno.
- **Cupos libres:** `cupos_totales − (entregados + pendientes)`.
- **Orden de espera:** reservas `EN_ESPERA` ordenadas por `(solicitada_en, id)`.

Se calcula en lugar de guardar un contador. Con el bloqueo por turno y
volúmenes pequeños el cálculo es barato, y desaparece el riesgo de que el
contador se desfase de la realidad.

### 8.2 Patrón de las operaciones que cambian cupos

Solicitar, cancelar, retirar y cerrar siguen el mismo patrón:

1. `BEGIN`.
2. `SELECT … FROM turno WHERE id = :id FOR UPDATE`.
3. Validar el estado actual (releyendo la reserva bajo el bloqueo).
4. Aplicar el cambio.
5. Insertar los eventos en la bitácora.
6. `COMMIT`.

Los turnos distintos no se bloquean entre sí. El orden de adquisición de
bloqueos siempre es primero el turno y luego las reservas, lo que evita
interbloqueos.

## 9. Diagramas de arquitectura

Los diagramas describen lo que se implementa. El worker de la alternativa B no
aparece porque fue descartado; su contraste se muestra en §9.4. El código
Mermaid es la fuente. Los PNG de `docs/adr/img/` se regeneran con
`docs/adr/render_diagramas.sh`.

### 9.1 C4 nivel 1: Contexto

```mermaid
flowchart LR
    est["👤 Estudiante<br/><small>Solicita cupo, consulta su estado<br/>e historial y cancela su reserva</small>"]
    per["👤 Personal del comedor<br/><small>Registra retiros, cierra el turno<br/>y consulta el tablero</small>"]
    adm["👤 Administrador<br/><small>Crea turnos: fecha, hora<br/>y número de almuerzos</small>"]
    sis["<b>Sistema de reservas MesaLibreUD</b><br/><small>Gestiona turnos, reservas, lista de espera,<br/>reasignaciones y entregas</small>"]
    aws["AWS Academy Sandbox<br/><small>Hospeda la solución en EC2<br/>y guarda secretos en SSM</small>"]
    gh["GitHub + GitHub Actions<br/><small>Pruebas, análisis, SBOM,<br/>imagen y despliegue</small>"]

    est -- "HTTPS: web y API JSON" --> sis
    per -- "HTTPS: web y API JSON" --> sis
    adm -- "HTTPS: panel admin" --> sis
    sis -- "se ejecuta en" --> aws
    gh -- "construye y despliega la versión" --> aws

    classDef persona fill:#fff2cc,stroke:#d6b656,color:#000
    classDef sistema fill:#dae8fc,stroke:#6c8ebf,color:#000,stroke-width:2px
    classDef externo fill:#f5f5f5,stroke:#666,color:#000
    class est,per,adm persona
    class sis sistema
    class aws,gh externo
```

No hay sistemas externos de negocio (correo, pagos o inicio de sesión único).
Notificar una reasignación por correo sería una mejora futura y queda fuera del
alcance.

### 9.2 C4 nivel 2: Contenedores

```mermaid
flowchart LR
    est["👤 Estudiante"]
    per["👤 Personal"]
    adm["👤 Administrador"]
    carga["Generador de carga<br/><small>k6 · otra máquina</small>"]

    subgraph ec2["EC2 · Docker Compose"]
        direction LR
        nginx["<b>Nginx</b><br/><small>Proxy inverso y balanceador<br/>round-robin · X-Request-ID</small>"]
        web1["<b>Django + Gunicorn</b> · réplica 1<br/><small>Vistas HTML, API REST /api/v1,<br/>servicios de dominio</small>"]
        web2["<b>Django + Gunicorn</b> · réplica 2<br/><small>solo en el ensayo de escalamiento</small>"]
        migrate["migrate<br/><small>contenedor de un solo uso:<br/>migraciones, datos demo, estáticos</small>"]
        db[("<b>PostgreSQL 16</b><br/><small>turnos, reservas, entregas, bitácora<br/>volumen persistente en EBS</small>")]
    end
    ssm["AWS SSM Parameter Store<br/><small>SecureString: contraseña BD,<br/>SECRET_KEY</small>"]

    est -- HTTPS --> nginx
    per -- HTTPS --> nginx
    adm -- HTTPS --> nginx
    carga -. HTTP .-> nginx
    nginx -- HTTP --> web1
    nginx -. HTTP .-> web2
    web1 -- "SQL · transacciones con FOR UPDATE" --> db
    web2 -. SQL .-> db
    migrate -- SQL DDL --> db
    ssm -. "deploy.sh lee los secretos con LabRole" .-> ec2

    classDef persona fill:#fff2cc,stroke:#d6b656,color:#000
    classDef cont fill:#dae8fc,stroke:#6c8ebf,color:#000
    classDef opt fill:#dae8fc,stroke:#6c8ebf,color:#000,stroke-dasharray: 5 5
    classDef datos fill:#f8cecc,stroke:#b85450,color:#000
    classDef ext fill:#ffe6cc,stroke:#d79b00,color:#000
    class est,per,adm,carga persona
    class nginx,web1,migrate cont
    class web2 opt
    class db datos
    class ssm ext
```

- **Nginx** es el único punto de entrada. Reparte entre una o dos réplicas de
  Django, que el ensayo de escalamiento compara, y genera el `X-Request-ID` para
  la trazabilidad.
- **Django** es el único componente que escribe en la base. No hay
  comunicación entre réplicas: todo el estado compartido vive en PostgreSQL.
- **Caché, mensajería y gRPC no se usan** (§12.3).

### 9.3 Secuencia UML: cancelar una reserva confirmada con reasignación (alternativa A)

```mermaid
sequenceDiagram
    autonumber
    actor Ana as Estudiante (Ana)
    participant N as Nginx
    participant D as Django (API + servicio)
    participant P as PostgreSQL

    Ana->>N: POST /api/v1/reservas/{id}/cancelar/
    N->>D: reenvía con X-Request-ID
    D->>D: autentica y verifica que la reserva es de Ana (si no, 404)
    D->>P: BEGIN · SELECT turno WHERE id=:t FOR UPDATE
    Note over D,P: Bloqueo del turno: las operaciones de ESTE turno<br/>quedan serializadas hasta el COMMIT
    D->>P: SELECT reserva WHERE id=:id (estado actual)
    alt estado = CONFIRMADA
        D->>P: UPDATE reserva SET estado='CANCELADA'<br/>INSERT evento CANCELADA
        D->>P: SELECT primera EN_ESPERA<br/>ORDER BY solicitada_en, id LIMIT 1 FOR UPDATE
        opt hay alguien en espera (Camila)
            D->>P: UPDATE Camila SET estado='CONFIRMADA'<br/>INSERT evento CUPO_REASIGNADO (reserva_relacionada = Ana)
        end
        D->>P: COMMIT
        D-->>N: 200 OK {estado: CANCELADA}
    else estado = EN_ESPERA
        D->>P: UPDATE CANCELADA, INSERT evento · COMMIT (sin reasignar)
        D-->>N: 200 OK
    else estado = CANCELADA (reintento)
        D->>P: COMMIT sin cambios (sin eventos nuevos)
        D-->>N: 200 OK idempotente
    else estado = ENTREGADA o EXPIRADA
        D->>P: ROLLBACK
        D-->>N: 409 Conflict
    end
    N-->>Ana: respuesta
```

| Pregunta del enunciado | Respuesta en el diagrama |
|---|---|
| ¿Qué estado verá el estudiante? | Solo estados coherentes. Camila pasa de `EN_ESPERA` a `CONFIRMADA` en el **mismo commit** que cancela a Ana. Antes del commit, cualquier lectura ve el estado anterior completo; después, el nuevo completo. |
| ¿Cómo se respeta el orden de espera? | Con `ORDER BY solicitada_en, id` ejecutado **bajo el bloqueo del turno** (pasos 4 y 7). Ninguna solicitud nueva puede colarse entre la cancelación y la promoción. |
| ¿Cómo se evita la doble asignación ante reintentos? | El reintento espera el bloqueo, relee la reserva, la encuentra `CANCELADA` y termina sin cambios. Dos reintentos simultáneos se serializan en el paso 4. |

### 9.4 Contraste: la misma operación con la alternativa B (descartada)

```mermaid
sequenceDiagram
    autonumber
    actor Ana as Estudiante (Ana)
    participant D as Django
    participant P as PostgreSQL
    participant W as Worker procesar_cancelaciones

    Ana->>D: POST cancelar
    D->>P: BEGIN · FOR UPDATE turno · UPDATE Ana=CANCELADA · <br/>INSERT cancelación pendiente · COMMIT
    D-->>Ana: 200 OK
    Note over P: VENTANA: cupo sin dueño, Camila aún EN_ESPERA.<br/>Una solicitud nueva podría tomar el cupo.
    W->>P: BEGIN · FOR UPDATE turno · SELECT pendientes no atendidas
    W->>P: UPDATE Camila=CONFIRMADA · INSERT CUPO_REASIGNADO · <br/>marcar pendiente atendida · COMMIT
```

### 9.5 Despliegue en AWS Academy

```mermaid
flowchart TB
    usuarios["👤 Estudiantes, personal y admin"]
    subgraph cicd["CI/CD (fuera de AWS)"]
        repo["Repositorio GitHub"] --> gha["GitHub Actions<br/><small>lint, análisis estático, pruebas, SBOM,<br/>escaneo, imagen Docker</small>"]
        secrets["GitHub Secrets<br/><small>llave SSH y token del registro</small>"] --> gha
        gha -- push --> reg["GHCR<br/><small>registro de imágenes</small>"]
    end
    subgraph aws["AWS Cloud · us-east-1"]
        subgraph vpc["VPC · subred pública"]
            subgraph sg["Security group: 80/443 abiertos · 22 solo IP del desarrollador"]
                subgraph app["EC2 app (t3.small) · LabInstanceProfile"]
                    nginx2["Nginx"] --> w1["Django r1"]
                    nginx2 -.-> w2["Django r2"]
                    w1 --> pg[("PostgreSQL 16")]
                    w2 -.-> pg
                end
            end
            gen["EC2 generador de carga<br/>(t3.micro, k6)"]
            ebs[("EBS gp3<br/>volumen de PostgreSQL")]
        end
        ssm2["SSM Parameter Store<br/>(SecureString)"]
    end
    usuarios -- HTTPS --> nginx2
    gha -- "SSH: deploy.sh" --> app
    reg -- "docker pull" --> app
    gen -. "carga HTTP" .-> nginx2
    pg --- ebs
    ssm2 -. "lee secretos (LabRole)" .-> app
```

La región es `us-east-1` y el sandbox tiene una VPC con subred pública. La
instancia de la aplicación es una **t3.small** (2 vCPU, 2 GB): la t2.micro del
borrador (1 vCPU, 1 GB) no permite comparar 1 y 2 réplicas, porque con un solo
núcleo la segunda réplica no añade capacidad real. Una segunda EC2 pequeña
ejecuta el generador de carga para no competir por CPU con la aplicación. El
`LabRole` se adjunta mediante `LabInstanceProfile`.

## 10. Contrato de la API (`/api/v1/`)

El contrato formal se publica en OpenAPI 3 (`docs/api/openapi.yaml`, generado
con drf-spectacular; ver [ADR 0002](ADR_0002_api_rest_drf_openapi.md)). Las
vistas HTML existentes usan los mismos servicios de dominio.

| Método y ruta | Rol | Respuestas |
|---|---|---|
| `GET /api/v1/turnos/` | autenticado | 200 lista de turnos con cupos calculados |
| `POST /api/v1/turnos/` | Administrador | 201 · 400 validación · 403 |
| `POST /api/v1/turnos/{id}/solicitudes/` | Estudiante | 201 `CONFIRMADA`/`EN_ESPERA` · 409 ya tiene una activa · 422 turno cerrado o pasado · 404 |
| `GET /api/v1/reservas/` | Estudiante | 200 sus reservas (activas e historial) |
| `GET /api/v1/reservas/{id}/` | Estudiante titular | 200 estado, posición en espera e historial de eventos · 404 si es ajena |
| `POST /api/v1/reservas/{id}/cancelar/` | Estudiante titular | 200 (también idempotente) · 409 `ENTREGADA`/`EXPIRADA` · 404 |
| `POST /api/v1/reservas/{id}/retiro/` | Personal | 200 (también idempotente) · 409 no confirmada · 404 |
| `GET /api/v1/turnos/{id}/tablero/` | Personal | 200 entregados, pendientes, cupos libres, en espera, reasignaciones, invariante |
| `POST /api/v1/turnos/{id}/cerrar/` | Personal / Administrador | 200 (también idempotente) con número de expiradas |
| `GET /healthz` · `GET /readyz` | público | 200 vivo · 200/503 según la conexión a la BD |

Errores con cuerpo uniforme `{"codigo": "...", "detalle": "..."}`. Ninguna
operación necesita un `Idempotency-Key`: cancelar, retirar y cerrar son
idempotentes por estado, y repetir `solicitar` devuelve 409 con el id de la
reserva activa, lo que permite al cliente recuperarse.

## 11. Trazabilidad de datos y consistencia

| Dato | Quién escribe | Consistencia exigida | ¿Admite demora? |
|---|---|---|---|
| Turno | Django (Administrador, vía admin o API) | Inmediata | No |
| Reserva y su estado | Django, `services.py`, bajo bloqueo del turno | Inmediata (serializable por turno) | No |
| Entrega | Django (Personal), en la misma transacción que `ENTREGADA` | Inmediata, con `UNIQUE` | No |
| Bitácora `EventoReserva` | Django, en la **misma transacción** que el cambio | Inmediata; solo inserción | No |
| Cierre del turno y `EXPIRADA` | Django (Personal), bajo bloqueo | Inmediata | No |
| Tablero del personal | Nadie: se calcula al consultar | Lectura de datos confirmados | No (sin caché) |
| Estado y posición del estudiante | Nadie: se calcula | Lectura de datos confirmados | No |
| Sesiones y tokens de autenticación | Django | Inmediata | No |
| Logs de acceso (Nginx/Gunicorn) | Contenedores, hacia stdout | Eventual | **Sí** (segundos) |
| Métricas y resultados de carga | k6, `docker stats` | Eventual | **Sí** |
| Informes de pruebas, SBOM y escaneos | CI (GitHub Actions) | Por ejecución | **Sí** (minutos) |
| Informes históricos de turnos pasados | — (futuro) | Eventual | **Sí**: podría salir de una réplica de lectura o una caché, pero no se justifica con este volumen |

Todo lo que afecta a la invariante o a lo que ve el estudiante exige
consistencia inmediata y vive en una sola base PostgreSQL. Solo los datos de
operación (logs, métricas e informes) admiten demora.

## 12. Decisiones secundarias

### 12.1 Manejo de secretos

| Opción | Valoración | Decisión |
|---|---|---|
| AWS Secrets Manager | No está habilitado en el laboratorio. | Descartada |
| **SSM Parameter Store (SecureString)** | Sin costo en el nivel estándar. La EC2 lo consulta con el LabRole, sin claves de acceso ni archivos en disco. Acceso verificado en la sesión del 1 de diciembre (`put`/`get`/`delete`). | **Adoptada** |
| Docker secrets desde GitHub Secrets | El secreto queda en un archivo de la EC2 (riesgo residual). | Plan B |
| Archivo `.env` | Fácil de filtrar o versionar por error. | Solo en desarrollo local |

Los GitHub Secrets guardan solo la llave SSH y el token del registro. La
imagen Docker **no contiene secretos**: se inyectan como variables de entorno
al arrancar.

### 12.2 Nginx como balanceador en lugar de un ALB

Nginx tiene menor costo y pide menos permisos que un Application Load Balancer,
y basta para comparar 1 y 2 réplicas en una sola instancia. La distribución se
verifica con `$upstream_addr` en el log de acceso.

### 12.3 Sin mensajería, caché ni gRPC

- **Mensajería** (SQS, RabbitMQ): solo serviría para la alternativa B, que fue
  descartada.
- **Caché** (Redis): el tablero es una consulta pequeña, y una caché
  introduciría lecturas obsoletas justo donde se exige consistencia inmediata.
- **gRPC:** hay un solo servicio y no hay comunicación entre servicios. REST
  sobre HTTP basta para los clientes web y para el generador de carga.

### 12.4 Sin Kubernetes

Kubernetes no está justificado. La solución cabe en un nodo. El Learner Lab no
permite crear los roles IAM que EKS necesita, y su costo y el tiempo de
operación superan el presupuesto y la capacidad de un equipo de dos personas. Docker Compose
cubre lo que se necesita: varias réplicas con `--scale`, reinicio de
contenedores, volúmenes persistentes y healthchecks.

### 12.5 Calcular el estado en lugar de guardar un contador

Ver §8.1.

## 13. Costo estimado

Precios de referencia on-demand en `us-east-1`. Deben verificarse en la consola
del laboratorio.

| Recurso | Precio de referencia | Uso estimado | Costo estimado |
|---|---|---|---|
| EC2 t3.small (aplicación) | ~0,021 USD/h | 4 sesiones × 3 h | ~0,25 USD |
| EC2 t3.micro (generador de carga) | ~0,010 USD/h | 2 sesiones × 3 h | ~0,06 USD |
| EBS gp2 26 GB (16 raíz + 10 datos; el sandbox no permite gp3) | ~0,10 USD/GB-mes | ~15 h | ~0,05 USD |
| SSM Parameter Store (estándar) | sin costo | 2 parámetros | 0 USD |
| Transferencia de datos | despreciable | — | ~0 USD |
| **Total estimado** | | | **< 1 USD** |

La alternativa B añadiría un contenedor más en la misma instancia (sin costo
directo, pero con memoria), o una instancia más si se separara el worker.

## 14. Verificación con el caso de la ficha

| Paso | Ana | Bruno | Camila | Libres | En espera |
|---|---|---|---|---|---|
| Turno abierto con 2 cupos | | | | 2 | 0 |
| Ana solicita | CONFIRMADA | | | 1 | 0 |
| Bruno solicita | CONFIRMADA | CONFIRMADA | | 0 | 0 |
| Camila solicita | CONFIRMADA | CONFIRMADA | EN_ESPERA | 0 | 1 |
| Se cancela la reserva de Ana | CANCELADA | CONFIRMADA | CONFIRMADA (reasignado) | 0 | 0 |
| Se repite la cancelación de Ana | CANCELADA (sin cambios) | CONFIRMADA | CONFIRMADA | 0 | 0 |
| Se registra dos veces el retiro de Bruno | CANCELADA | ENTREGADA | CONFIRMADA | 0 | 0 |

**Tablero esperado:** 1 entregado, 1 pendiente de retiro, 0 cupos libres, 0 en
espera y 1 reasignación (Ana → Camila). El historial de Camila muestra
`SOLICITADA → PUESTA_EN_ESPERA → CUPO_REASIGNADO`, con la reserva de Ana como
relacionada. La invariante (1 + 1 = 2 ≤ 2) se cumple en cada paso.

Consulta SQL de verificación (prueba de integración, Fase 3):

```sql
SELECT
  (SELECT count(*) FROM reservas_eventoreserva e JOIN reservas_reserva r ON r.id = e.reserva_id
     WHERE r.turno_id = :t AND e.tipo = 'CUPO_REASIGNADO')           AS reasignaciones, -- 1
  (SELECT count(*) FROM reservas_entrega en JOIN reservas_reserva r ON r.id = en.reserva_id
     WHERE r.turno_id = :t)                                           AS entregas,       -- 1
  (SELECT count(*) FROM reservas_reserva WHERE turno_id = :t AND estado = 'CONFIRMADA') AS pendientes, -- 1
  (SELECT count(*) FROM reservas_reserva WHERE turno_id = :t AND estado = 'EN_ESPERA')  AS en_espera;  -- 0
```

## 15. Matriz de trazabilidad: reglas y pruebas

| Regla | Prueba existente (commit `46852eb`) | Prueba prevista (Fase 3) |
|---|---|---|
| Confirmar si hay cupo | `test_confirma_cuando_hay_cupo` | caso límite cupos=1 |
| Poner en espera si no hay cupo | `test_pasa_a_espera_cuando_no_hay_cupo` | posición en espera 1..n |
| Una solicitud activa por turno | `test_rechaza_solicitud_duplicada` | carrera de dos solicitudes simultáneas del mismo estudiante; 409 por API |
| Re-solicitar tras cancelar, al final | — | `test_resolicitar_tras_cancelar_va_al_final` |
| Turno cerrado o pasado | `test_rechaza_turno_cerrado` | `test_rechaza_turno_pasado`; 422 por API |
| Promover al primero en espera | `test_promueve_primero_en_espera_y_registra_reasignacion` | — |
| Desempate por `id` | `test_desempate_por_id` | — |
| Cancelar con lista vacía | `test_cancelar_con_lista_vacia_no_reasigna` | — |
| Cancelar `EN_ESPERA` sin reasignar | — | `test_cancelar_en_espera_no_reasigna` |
| Cancelación idempotente | `test_cancelar_dos_veces_no_reasigna_dos_veces` | dos cancelaciones simultáneas → 1 reasignación |
| No cancelar entregada | `test_cancelar_entregada_rechazada` | 409 por API |
| Solo el titular cancela | `test_estudiante_no_accede_a_tablero_del_personal` (acceso por rol) | reserva ajena → 404 (vista y API) |
| Retiro idempotente | `test_retirar_dos_veces_no_suma_entregas` | dos retiros simultáneos → 1 entrega |
| Retirar solo confirmada | — | retirar `EN_ESPERA` → 409 |
| Cerrar turno → `EXPIRADA` | — | `test_cerrar_turno_expira_espera`, cierre idempotente |
| Invariante | `test_invariante_en_escenario_completo` | N solicitudes concurrentes; reconstrucción desde la bitácora |
| Caso de la ficha | `test_ficha_ana_bruno_camila` (dominio) | por API + SQL + BD limpia |
| Contrato de la API | — | validación contra `openapi.yaml` y casos de borde |

## 16. Previsto vs. medido

| Aspecto | Previsto | Medido | Fuente |
|---|---|---|---|
| Pruebas automatizadas | 100 % verdes | **83/83** verdes (incluye observabilidad, seguridad y arquitectura); cobertura 96 %; contrato 43/43 combinaciones | Fases 3, 5b y 6 ([informe](../pruebas/reportes/INFORME_PRUEBAS.md)) |
| Caso de la ficha | 1 entrega, 1 pendiente, 0 libres, 0 en espera, 1 reasignación | **Cumple** por API + SQL en BD migrada y BD limpia, y contra la URL pública (HTTPS) | Fases 3 y 4 |
| Reasignaciones duplicadas ante reintentos concurrentes | 0 | **0** (dos cancelaciones simultáneas → 1 reasignación, I05) | Fase 3 |
| Violaciones de la invariante bajo carga | 0 | **0**: máximo reconstruido del historial = 30 ≤ 30 en 16 turnos, ~9 400 eventos y 571 reasignaciones | Fase 5a |
| SLO de latencia: p95 de lecturas y escrituras | < 300 ms | **Cumple a 40 op/s** (p95 42/39 ms con 1 réplica). **No cumple a 110 op/s**: la capacidad máxima de la t3.small ronda las 90 op/s (p95 ≈ 3,2 s) | Fase 5a ([resultados](../escalamiento/README.md)) |
| Tasa de errores bajo carga | < 1 % (excluye 409/422 de negocio) | **0 %** en las 4 ejecuciones, incluso saturado | Fase 5a |
| Mejora con 2 réplicas | Mejora en lecturas; poca o ninguna en escrituras sobre un mismo turno (bloqueo y BD) | **Ninguna** (81,7 frente a 90,3 op/s): el límite es la CPU de la EC2 (2 vCPU compartidos), no el bloqueo; las escrituras no son más lentas que las lecturas | Fase 5a |
| Ventana «cupo sin dueño» | A: 0 ms · B: > 0 | A: 0 por construcción (misma transacción); B no se implementó (opcional) | Fase 5a |
| Recuperación tras caída de un contenedor | < 60 s sin pérdida de datos confirmados | Réplica web caída: **0 errores 5xx** (Nginx reintenta en la otra) y sana en 19 s. PostgreSQL detenido 30 s: API **503** (nunca 500), recuperación sola. Reinicio de la EC2: **29,6 s**, huella de datos idéntica | Fases 4 y 5b ([operación](../operacion/README.md)) |
| Respaldo | Restaurable | `pg_dump` restaurado en una base temporal con la misma huella (md5 de la bitácora) | Fase 5b |
| Seguridad | 0 secretos y 0 vulnerabilidades corregibles | Gitleaks 0 en todo el historial; Bandit y pip-audit 0; Trivy: 0 con corrección tras parchear Debian y quitar pip de la imagen; 20 amenazas STRIDE con control y evidencia | Fase 5b ([seguridad](../seguridad/MODELO_AMENAZAS.md)) |
| Costo del sandbox | < 1 USD | ~0,10 USD por sesión de 3 h (t3.small + t3.micro + 34 GB gp2, precios de referencia) | Fases 4 y 5a |

## 17. Supuestos y pendientes

- SLO de latencia (300 ms): ratificado tras la corrida exploratoria de la
  Fase 5a, que fijó los niveles en 40 y 110 op/s. El criterio de reversión
  (§5.2) **no se cumple**: el límite medido es la CPU de la instancia, no el
  bloqueo de la alternativa A.
- La alternativa B se mide solo si el tiempo lo permite. Si no, la tabla §5.2
  se justifica con el análisis.
- HTTPS: certificado autofirmado o HTTP en la IP pública, según lo que permita
  el laboratorio (sin dominio propio). Se documenta en la Fase 4.
- Observabilidad: implementada con logs JSON, `X-Request-ID` y SLI derivados
  del log de Nginx (Fase 5b). Prometheus, Grafana y trazas OpenTelemetry quedan
  como deuda registrada (ver `docs/DEUDA_TECNICA.md`).
