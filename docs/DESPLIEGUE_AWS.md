# Despliegue en AWS Academy y CI/CD

Guía reproducible para desplegar **MesaLibreUD** desde una **copia limpia del
repositorio** en el sandbox de AWS Academy, operarlo y retirarlo. Arquitectura y
decisiones: [ADR 0001 §9.5 y §12](adr/ADR_0001_reasignacion_de_cupos.md).
Evidencia de la última ejecución:
[`despliegue/EVIDENCIA_DESPLIEGUE.md`](despliegue/EVIDENCIA_DESPLIEGUE.md).

## 1. Qué se despliega

```
Internet ──HTTPS 443 / HTTP 80──▶ EC2 t3.small (Amazon Linux 2023, IMDSv2)
                                  └─ Docker Compose (proyecto "mesalibre")
                                     ├─ nginx    TLS, redirección 80→443, X-Request-ID, balanceo
                                     ├─ web ×N   Django + Gunicorn (usuario sin root, healthcheck)
                                     ├─ migrate  migraciones + datos demo + estáticos (una vez)
                                     └─ db       PostgreSQL 16 → volumen EBS montado en /data
SSM Parameter Store (SecureString) ── secretos ──▶ leídos por el operador o por CI
```

| Recurso | Valor |
|---|---|
| Región | `us-east-1` |
| VPC | "Work VPC" del sandbox (subred pública con IP pública automática) |
| EC2 | `t3.small` (2 vCPU, 2 GB): permite comparar 1 y 2 réplicas en la Fase 5 |
| Discos | raíz 16 GB + **datos 10 GB** para PostgreSQL; `gp2`, cifrados, se borran al terminar la instancia |
| Security group | `mesalibre-app-sg`: 80 y 443 desde Internet, **22 solo desde la IP del desarrollador (/32)** |
| Secretos | `/mesalibre/db/password` y `/mesalibre/django/secret_key` (SecureString, generados al azar) |
| Etiquetas | `Project=mesalibre` en todo lo creado (facilita el retiro) |
| Kubernetes | **No** (ADR §12.4): un solo nodo; el sandbox no permite crear roles IAM para EKS; Compose cubre réplicas, reinicio, volúmenes y healthchecks |

### Restricciones del sandbox (verificadas en la política `lab_policy`)

| Restricción | Consecuencia en el diseño |
|---|---|
| Sin `iam:PassRole` | La EC2 se lanza **sin rol IAM**. Los secretos los lee de SSM el operador (o CI) y los entrega a la instancia **en memoria, por SSH (stdin)**: no se escriben en disco. `deploy/deploy.sh` también sabe leerlos de SSM si la instancia tuviera un rol. |
| Volúmenes solo `gp2`/`standard`, ≤ 35 GB | `TIPO_VOLUMEN=gp2` en `deploy/aws/config.env` |
| Tipos de instancia hasta `*.medium` | `t3.small` |
| Solo AMI de Amazon | Amazon Linux 2023 (parámetro público de SSM) |
| Credenciales y sandbox temporales (~3 h); al reiniciar, el sandbox queda vacío | Todo el aprovisionamiento es un script idempotente que se re-ejecuta en minutos |

## 2. Requisitos del operador

- Git Bash (Windows) o una terminal bash (Linux/macOS), `ssh`, `curl`, `openssl`, `jq`.
- AWS CLI v1 o v2. En Windows sin permisos de administrador:
  ```bash
  python -m venv ~/.venv-awscli && ~/.venv-awscli/Scripts/python -m pip install awscli
  export AWS_CMD="$HOME/.venv-awscli/Scripts/python.exe -m awscli"
  ```
- Credenciales de la sesión del laboratorio en un **perfil local** (nunca en el repo):
  ```bash
  $AWS_CMD configure --profile mesalibre-lab     # access key, secret key, us-east-1
  export AWS_PROFILE=mesalibre-lab
  ```
- La llave `vockey` del laboratorio en `~/.ssh/labsuser.pem`. En Windows hay que restringir su ACL (PowerShell):
  `icacls $env:USERPROFILE\.ssh\labsuser.pem /inheritance:r /grant:r "$($env:USERNAME):(R)"`.
- **Cada sandbox nuevo genera otra `vockey`.** Si la huella no coincide con el `.pem`
  descargado, se puede crear una llave propia del proyecto y usarla con las variables
  `NOMBRE_LLAVE` y `LLAVE_SSH` (la clave privada queda solo en `~/.ssh`):
  ```bash
  $AWS_CMD ec2 create-key-pair --key-name mesalibre-llave --query KeyMaterial --output text > ~/.ssh/mesalibre-llave.pem
  export NOMBRE_LLAVE=mesalibre-llave LLAVE_SSH=~/.ssh/mesalibre-llave.pem
  ```

## 3. Paso a paso

```bash
# 1) Infraestructura (idempotente, 3–5 min): secretos, security group, EC2 + Docker
bash deploy/aws/aprovisionar.sh

# 2) Despliegue de una versión (copia limpia del commit con git archive; build en la EC2)
bash deploy/aws/desplegar.sh            # HEAD
bash deploy/aws/desplegar.sh 1a2b3c4    # otro commit
ESCALA=2 bash deploy/aws/desplegar.sh   # dos réplicas de web (Fase 5)

# 3) Verificación y evidencia saneada (sin IPs ni IDs)
bash deploy/aws/verificar.sh > docs/despliegue/EVIDENCIA_DESPLIEGUE.md
source deploy/aws/.estado.env
BASE_URL="https://$IP_PUBLICA" CURL_OPTS=-k bash scripts/ficha_api.sh   # RESULTADO: OK

# 4) Retiro de TODOS los recursos (pide confirmación y verifica que no quede nada)
bash deploy/aws/retirar.sh
```

Salidas esperadas de `desplegar.sh`:
```
[deploy] Listo: https://<IP_PUBLICA_EC2>/  (versión <commit>, réplicas web=1)
  HTTP  /healthz -> 200
  HTTP  /        -> 301 (redirige a HTTPS)
  HTTPS /readyz  -> {"estado": "ok", "bd": "ok"}
```

**Acceso.** Abrir `https://<IP_PUBLICA_EC2>/`. El certificado es autofirmado (no hay
dominio en el sandbox), así que el navegador pide aceptar el riesgo. Usuarios demo:
`admin`/`admin123`, `personal`/`personal123`, `ana`·`bruno`·`camila`/`demo12345`.
La documentación de la API está en `/api/docs/`.

**Qué hace cada script**

| Script | Dónde corre | Hace |
|---|---|---|
| `deploy/aws/aprovisionar.sh` | Operador | Valida identidad, VPC, subred y llave; crea los secretos en SSM; crea el security group y la regla SSH a tu IP; lanza la EC2 con `user-data.sh`; espera a Docker; guarda los IDs en `deploy/aws/.estado.env` (ignorado por git) |
| `deploy/aws/user-data.sh` | EC2, al crearla | Instala Docker, Compose, Buildx, `git` y `jq`; crea 1 GB de swap; formatea y monta el volumen de datos en `/data` |
| `deploy/aws/desplegar.sh` | Operador o CI | `git archive` del commit → `/opt/mesalibre/releases/<sha>` (conserva 3 versiones); lee SSM; ejecuta `deploy.sh` pasando los secretos por stdin; verifica desde fuera |
| `deploy/deploy.sh` | EC2 | Certificado autofirmado para la IP; `docker compose` con el overlay de producción (build local, o `IMAGE` de GHCR); réplicas con `ESCALA`; espera `/readyz` |
| `deploy/aws/verificar.sh` | Operador | Evidencia en Markdown con IPs e IDs reemplazados por marcadores |
| `deploy/aws/retirar.sh` | Operador | Termina instancias, borra volúmenes sueltos, el security group y los secretos; verifica que el conteo final sea 0 |

## 4. Configuración y secretos

| Dato | Dónde vive | En la imagen |
|---|---|---|
| `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD` | SSM Parameter Store (SecureString) | No |
| `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | Los calcula `deploy.sh` con la IP pública (IMDSv2) | No |
| `DJANGO_DEBUG=false`, `DJANGO_HTTPS=true` | `docker-compose.prod.yml` | No |
| Parámetros no secretos (región, tipo de instancia, discos) | `deploy/aws/config.env` (versionado) | No |
| Llave SSH y credenciales del lab | `~/.ssh` y `~/.aws` del operador; GitHub Secrets para CI | No |

El overlay de producción **falla si falta un secreto**
(`${VAR:?falta ...}`); no hay contraseñas por defecto. Riesgo residual
documentado: las variables de entorno de los contenedores son visibles con
`docker inspect` para quien tenga acceso de administrador a la instancia (solo la
llave `vockey`, con SSH restringido a la IP del desarrollador).

## 5. CI/CD (GitHub Actions)

**`.github/workflows/ci.yml`** (en cada PR y en cada push a `main`):

| Job | Pasos |
|---|---|
| `calidad` | Gitleaks sobre todo el historial (falla si hay secretos), Ruff (incluye reglas de seguridad `S`), Bandit (severidad ≥ media, también `ops/`) y pip-audit sobre `requirements.txt` |
| `pruebas` | Servicio PostgreSQL 16; `check`, `makemigrations --check`, `check --deploy`; contrato OpenAPI igual al generado; 80 pruebas con cobertura ≥ 90 % e informe; ficha por HTTP en BD migrada y BD limpia; artefactos con los reportes |
| `imagen` | Build con Buildx y caché; Trivy (tabla de HIGH/CRITICAL, y **falla con CRITICAL corregibles**); **SBOM CycloneDX** como artefacto; en `main`, push a `ghcr.io/<owner>/<repo>:sha-<commit>` y `:latest` |

**`.github/workflows/deploy.yml`** (manual, `workflow_dispatch`): lee las
credenciales de la sesión del lab desde GitHub Secrets (`AWS_ACCESS_KEY_ID`,
`AWS_SECRET_ACCESS_KEY` y, si existe, `AWS_SESSION_TOKEN`) y la llave
(`EC2_SSH_KEY`). Localiza la instancia `mesalibre-app` y ejecuta el **mismo**
`deploy/aws/desplegar.sh` con `IMAGE=ghcr.io/...:sha-<commit>`. El
`GITHUB_TOKEN` para descargar la imagen viaja por stdin y se cierra la sesión del
registro después del `pull`. Termina con la prueba de humo `scripts/ficha_api.sh`
contra la URL pública. Es manual porque las credenciales y la IP cambian en cada
sesión del laboratorio: hay que actualizar los secretos de GitHub en cada sesión.

## 6. Consumo de recursos

Estimación con precios on-demand de referencia en `us-east-1` (verificar en la
consola del laboratorio):

| Recurso | Precio de referencia | Por sesión de 3 h |
|---|---|---|
| EC2 t3.small | ~0,021 USD/h | ~0,06 USD |
| EBS gp2 26 GB | ~0,10 USD/GB-mes | ~0,01 USD |
| SSM Parameter Store estándar | sin costo | 0 |

Consumo medido en reposo (ver evidencia): web ≈ 120 MiB, PostgreSQL ≈ 35 MiB,
Nginx ≈ 8 MiB de RAM; disco raíz ≈ 3,8 GB usados (imágenes).

## 7. Operación

```bash
source deploy/aws/config.env && source deploy/aws/.estado.env
ssh -i ~/.ssh/labsuser.pem ec2-user@$IP_PUBLICA
# en la EC2:
docker ps --filter label=com.docker.compose.project=mesalibre
docker logs -f mesalibre-web-1                      # logs de Django/Gunicorn
docker logs -f mesalibre-nginx-1                    # incluye upstream=<réplica> rid=<X-Request-ID>
```

- **Reinicio y persistencia:** servicios con `restart: unless-stopped`, Docker se
  habilita al arrancar y los datos de PostgreSQL están en el volumen EBS
  (`/data/postgres`). Probado con un reinicio completo de la EC2: `/readyz`
  volvió en ~30 s y los datos se conservaron (ver la evidencia).
- **Nueva versión:** `bash deploy/aws/desplegar.sh <commit>` (sin tiempo de
  inactividad de la base; `web` y `nginx` se recrean).

## 8. Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `Parameter name must be a fully qualified name` | Git Bash convierte `/mesalibre/...` en una ruta de Windows: los scripts usan `MSYS_NO_PATHCONV=1`. Ejecutar siempre los scripts, no los comandos sueltos |
| `not authorized to perform: iam:PassRole` | El sandbox no permite asociar roles: dejar `PERFIL_IAM` vacío (valor por defecto) |
| SSH `Permission denied (publickey)` | PEM equivocado, o ACL abierta en Windows (aplicar el `icacls` de la sección 2) |
| SSH se queda esperando | Cambió tu IP pública: re-ejecutar `aprovisionar.sh`, que agrega la regla /32 para la IP actual |
| El navegador alerta del certificado | Esperado (autofirmado). Continuar, o usar `curl -k` |
| `falta DJANGO_SECRET_KEY` | Se ejecutó Compose sin pasar por `deploy.sh`; usar `desplegar.sh` |
