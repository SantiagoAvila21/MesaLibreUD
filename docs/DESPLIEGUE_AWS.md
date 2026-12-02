# Despliegue en AWS Academy (sandbox Learner Lab)

Documentación paso a paso de cómo se montó **MesaLibreUD** (Django + PostgreSQL +
Docker Compose) en la instancia EC2 del sandbox, siguiendo el ADR 0001
(secciones 9.4 y 10.3).

> **Fecha:** 1–2 de diciembre de 2026 · **Región:** `us-east-1` · **Cuenta:** `013346325863`

---

## 1. Inventario del sandbox

| Recurso | Valor |
|---|---|
| Región | `us-east-1` (N. Virginia) |
| Cuenta | `013346325863` |
| Rol de consola (mis credenciales) | `voclabs` (`user5337370=Santiago_Avila`) |

### Instancias EC2

| Rol | ID | Tipo | IP pública | IP privada | Key | Perfil IAM |
|---|---|---|---|---|---|---|
| **App** (despliegue) | `i-0ae85549387509a6d` | `t2.micro` (1 vCPU, 1 GB) | `34.205.43.132` | `10.0.0.130` | `vockey` | `LabInstanceProfile` (era `Work-Role`) |
| IDE / generador de carga | `i-02ba359974e88da08` | `t3.medium` | `98.87.229.93` | `10.0.1.75` | — | VSCode instance profile |

- AMI: `al2023-ami-2023.12.20261127.0` (Amazon Linux 2023, x86_64).
- La instancia **app** está en `VPC vpc-08aac25b30b0f7df6`, subnet pública,
  security group **`Ec2SecurityGroup`** (`sg-0035b838fbabb9d0d`).
- La instancia IDE está en otra VPC (`vpc-06eae9267d06efddb`).

### Roles IAM relevantes

| Rol | Permisos clave |
|---|---|
| `EC2InstanceRole` (perfil `Work-Role`) | **Sin** acceso a SSM → por eso fallaba el Parameter Store |
| `LabRole` (perfil `LabInstanceProfile`) | `ssm:*`, `AmazonSSMManagedInstanceCore`, `AmazonEC2ContainerRegistryReadOnly` (ECR) |

**Decisión:** se reasignó `LabInstanceProfile` (LabRole) a la instancia app,
como indica el ADR ("usar el LabRole existente"). Con esto, SSM Parameter Store
funciona desde la EC2 y además se confirma el acceso a ECR.

---

## 2. Configuración local (AWS CLI)

La consola local no tenía AWS CLI. Se instaló v2 en un directorio de usuario
(sin `sudo`):

```bash
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o awscliv2.zip
unzip -q -o awscliv2.zip
./aws/install -i "$HOME/.local/aws-cli" -b "$HOME/.local/bin" --update
```

Credenciales temporales del sandbox → `~/.aws/credentials`:

```ini
[default]
aws_access_key_id=ASIA...
aws_secret_access_key=...
aws_session_token=...
```

Región → `~/.aws/config`:

```ini
[default]
region = us-east-1
output = json
```

Verificación:

```bash
aws sts get-caller-identity
# → Account 013346325863, rol voclabs/user5337370=Santiago_Avila
```

---

## 3. Acceso SSH a la EC2

Se usó la llave provista (`labsuser.pem`, key name `vockey`). En WSL los permisos
de `/mnt/c` no aplican, así que se copió a `~/.ssh/` y se puso `600`:

```bash
cp labsuser.pem ~/.ssh/labsuser.pem
chmod 600 ~/.ssh/labsuser.pem
ssh -i ~/.ssh/labsuser.pem ec2-user@34.205.43.132
```

> La llave **no** se versiona: se añadió `*.pem` a `.gitignore`.

---

## 4. Reasignación del rol IAM (LabRole)

La EC2 traía `EC2InstanceRole`, que no permite `ssm:PutParameter/GetParameter/
DeleteParameter` (verificado empíricamente). Se cambió a `LabRole`:

```bash
# Ver asociación actual
aws ec2 describe-iam-instance-profile-associations \
  --region us-east-1 \
  --filters "Name=instance-id,Values=i-0ae85549387509a6d"

# Reemplazar perfil
aws ec2 replace-iam-instance-profile-association \
  --region us-east-1 \
  --association-id iip-assoc-0e07226be2076587e \
  --iam-instance-profile "Name=LabInstanceProfile"
```

Verificación desde la EC2 (los tres comandos del ADR 10.3):

```bash
aws ssm put-parameter --region us-east-1 --name /mesalibre/test \
  --value "hola" --type SecureString --overwrite
aws ssm get-parameter --region us-east-1 --name /mesalibre/test \
  --with-decryption --query Parameter.Value --output text   # → hola
aws ssm delete-parameter --region us-east-1 --name /mesalibre/test
```

---

## 5. Preparación del sistema en la EC2

### Swap (la t2.micro tiene 1 GB de RAM)

```bash
sudo fallocate -l 1G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

### Docker + Compose

```bash
sudo dnf install -y docker
sudo systemctl enable --now docker
sudo usermod -aG docker ec2-user

# AL2023 no trae docker-compose-plugin por dnf → binario oficial:
sudo mkdir -p /usr/local/lib/docker/cli-plugins
sudo curl -sSL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
```

### Buildx (Compose v2 reciente lo exige)

Docker 25 traía buildx `0.12.2`; Compose pedía `>= 0.17.0`. Se actualizó:

```bash
VER=$(curl -s https://api.github.com/repos/docker/buildx/releases/latest | \
  grep -oP '"tag_name":\s*"v\K[0-9.]+' | head -1)
sudo curl -sSL "https://github.com/docker/buildx/releases/download/v${VER}/buildx-v${VER}.linux-amd64" \
  -o /usr/local/lib/docker/cli-plugins/docker-buildx
sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-buildx
```

Resultado: Docker `25.0.14`, Compose `v5.8.1`, buildx `v0.39.1`.

---

## 6. Secretos (SSM Parameter Store)

Se guardaron dos secretos como `SecureString` (fuente de verdad; la EC2 los lee
con el LabRole, sin archivos en disco):

```bash
aws ssm put-parameter --region us-east-1 --name /mesalibre/db/password \
  --value "$DB_PW" --type SecureString --overwrite
aws ssm put-parameter --region us-east-1 --name /mesalibre/django/secret_key \
  --value "$SK" --type SecureString --overwrite
```

Parámetros:

| Nombre | Uso |
|---|---|
| `/mesalibre/db/password` | contraseña de PostgreSQL |
| `/mesalibre/django/secret_key` | `DJANGO_SECRET_KEY` |

---

## 7. Security group

Se abrieron los puertos 80 y 443 (ADR 9.4) en `Ec2SecurityGroup`:

```bash
aws ec2 authorize-security-group-ingress --region us-east-1 \
  --group-id sg-0035b838fbabb9d0d \
  --ip-permissions '[{"IpProtocol":"tcp","FromPort":80,"ToPort":80,"IpRanges":[{"CidrIp":"0.0.0.0/0"}]},{"IpProtocol":"tcp","FromPort":443,"ToPort":443,"IpRanges":[{"CidrIp":"0.0.0.0/0"}]}]'
```

---

## 8. Subir el código

Desde la máquina local (excluyendo `.venv`, `.git`, `.pem`, `__pycache__`, etc.):

```bash
rsync -az --delete \
  -e "ssh -i $HOME/.ssh/labsuser.pem" \
  --exclude '.venv' --exclude '.git' --exclude '*.pem' --exclude '__pycache__' \
  --exclude '*.pyc' --exclude '.env' --exclude 'staticfiles' \
  ./ ec2-user@34.205.43.132:/home/ec2-user/app/
```

---

## 9. Despliegue

El script `deploy/deploy.sh` lee los secretos de SSM, inyecta las variables de
entorno y levanta Docker Compose:

```bash
cd /home/ec2-user/app
bash deploy/deploy.sh
```

Qué hace `deploy.sh`:

1. Obtiene la IP pública vía IMDSv2 (para `DJANGO_ALLOWED_HOSTS`).
2. Lee `/mesalibre/db/password` y `/mesalibre/django/secret_key` de SSM.
3. Exporta las variables y ejecuta `docker compose up -d --build`.

`docker-compose.yml` levanta: `db` (PostgreSQL, perfil de memoria bajo),
`migrate` (migraciones + datos demo + `collectstatic`, corre una vez), `web`
(Django/gunicorn) y `nginx` (puerto 80).

### Verificación

```bash
# Estado de los contenedores
docker compose ps

# La app responde por la IP pública
curl -i http://34.205.43.132/accounts/login/   # 200
```

Flujo end-to-end (login de `ana` → panel de estudiante):

```bash
curl -s -c cj.txt http://34.205.43.132/accounts/login/ -o login.html
CSRF=$(grep -oP 'name="csrfmiddlewaretoken" value="\K[^"]+' login.html)
curl -s -b cj.txt -c cj.txt \
  -d "username=ana&password=demo12345&csrfmiddlewaretoken=$CSRF" \
  -e http://34.205.43.132/accounts/login/ \
  http://34.205.43.132/accounts/login/ -o /dev/null
curl -s -b cj.txt http://34.205.43.132/estudiante/   # → "Bienvenido, Ana"
```

---

## 10. Comandos útiles de operación

```bash
# Logs
docker compose logs -f web
docker compose logs migrate

# Re-desplegar tras cambios
cd /home/ec2-user/app && rsync … && bash deploy/deploy.sh

# Tumbar / levantar
docker compose down          # mantiene el volumen de PostgreSQL
docker compose up -d
docker compose down -v       # borra también los datos

# Ensayo de escalamiento dentro del contenedor
docker compose exec web python manage.py ensayo_escalamiento --cupos 50 --solicitudes 200 --hilos 16
```

---

## 11. Resultados y decisiones

| Punto del ADR (sección 12) | Estado |
|---|---|
| Acceso a SSM Parameter Store desde la EC2 con LabRole | ✅ Verificado (tras reasignar LabRole) |
| Región | ✅ `us-east-1` |
| Acceso a Amazon ECR | ✅ LabRole tiene `AmazonEC2ContainerRegistryReadOnly` |
| Servicios: 2 EC2 + 1 EBS | App en `t2.micro`; IDE en `t3.medium` (posible generador de carga) |
| Observabilidad | Logs de Docker (mínimo del ADR) |

**Pendientes por resolver (fuera del alcance de esta sesión):**

- Reglas de negocio de la sección 7.3 (EXPIRADA, cancelación solo del estudiante,
  re-solicitar tras cancelar, turnos pasados).
- Ensayo de escalamiento **1 vs 2 réplicas** (la `t2.micro` de 1 GB solo admite 1
  réplica con holgura; conviene una instancia mayor para esa prueba).
- Definir el objetivo medible del ensayo (umbral de p95) y completar la tabla 5.2.
- TLS/HTTPS (443 abierto pero sin certificado todavía).
