# Evidencia del despliegue en AWS Academy

> Generado con `bash deploy/aws/verificar.sh`. Identificadores e IPs reemplazados por marcadores.

- Fecha: 2026-12-02T04:45:51-05:00
- Versión desplegada: `63fcb6330d52`
- Región: `us-east-1`

## 1. Infraestructura (AWS CLI)

### Instancia EC2
```
----------------------------------------
|           DescribeInstances          |
+------------+-------------------------+
|  AMI       |  ami-000d209a4fc9822c4  |
|  Estado    |  running                |
|  IMDSv2    |  required               |
|  IP        |  <IP_PUBLICA_EC2>         |
|  Llave     |  vockey                 |
|  PerfilIAM |  None                   |
|  Tipo      |  t3.small               |
|  VPC       |  <VPC_ID>  |
|  Zona      |  us-east-1a             |
+------------+-------------------------+
```

### Volúmenes EBS
```
--------------------------------------------------------------
|                       DescribeVolumes                      |
+-------------------+----------+---------------+-----+-------+
| BorrarAlTerminar  | Cifrado  |  Dispositivo  | GB  | Tipo  |
+-------------------+----------+---------------+-----+-------+
|  True             |  True    |  /dev/xvda    |  16 |  gp2  |
|  True             |  True    |  /dev/sdf     |  10 |  gp2  |
+-------------------+----------+---------------+-----+-------+
```

### Security group (reglas de entrada)
```
----------------------------------------------------
|              DescribeSecurityGroups              |
+--------------------+-------------------+---------+
|        Desc        |      Origen       | Puerto  |
+--------------------+-------------------+---------+
|  HTTP              |  0.0.0.0/0        |  80     |
|  SSH-desarrollador |  <IP_DESARROLLADOR>/32  |  22     |
|  HTTPS             |  0.0.0.0/0        |  443    |
+--------------------+-------------------+---------+
```

### Secretos en SSM Parameter Store (solo metadatos; los valores nunca se imprimen)
```
-------------------------------------------------------------
|                    DescribeParameters                     |
+-------------------------------+----------------+----------+
|            Nombre             |     Tipo       | Version  |
+-------------------------------+----------------+----------+
|  /mesalibre/db/password       |  SecureString  |  1       |
|  /mesalibre/django/secret_key |  SecureString  |  1       |
+-------------------------------+----------------+----------+
```

## 2. Verificación externa (desde el equipo del desarrollador)

```
HTTP  /healthz           -> 200
HTTP  /                  -> 301 https://<IP_PUBLICA_EC2>/ 
HTTPS /readyz            -> {"estado": "ok", "bd": "ok"}
HTTPS /api/v1/turnos/    -> 401 (sin token)
HTTPS /api/docs/         -> 200
```

### Cabeceras de seguridad (HTTPS)
```
HTTP/1.1 200 OK
Server: nginx
Set-Cookie: csrftoken=<valor>; expires=Wed, 01 Dec 2027 09:46:17 GMT; Max-Age=31449600; Path=/; SameSite=Lax; Secure
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
Referrer-Policy: same-origin
X-Request-ID: df2932f477613c8ae5b7a6eabb54d9e1
```

### Certificado TLS
```
subject=CN = <IP_PUBLICA_EC2>
notBefore=Dec  2 09:39:07 2026 GMT
notAfter=Jan  1 09:39:07 2027 GMT
X509v3 Subject Alternative Name: 
    IP Address:<IP_PUBLICA_EC2>
```

## 3. Dentro de la instancia

```
== Sistema
Amazon Linux 2023.12.20261127 · kernel 6.18.62-127.181.amzn2023.x86_64 · 2 vCPU · 1.9Gi RAM
== Docker
Docker version 25.0.14, build 0bab007
Docker Compose version v5.8.1
== Contenedores
NAMES                 IMAGE                        STATUS
mesalibre-nginx-1     nginx:alpine                 Up 46 seconds
mesalibre-web-1       mesalibre-web:63fcb6330d52   Up About a minute (healthy)
mesalibre-migrate-1   mesalibre-web:63fcb6330d52   Exited (0) About a minute ago
mesalibre-db-1        postgres:16-alpine           Up 7 minutes (healthy)
== Usuario del proceso Django (no root)
uid=10001(app) gid=10001(app) groups=10001(app)
== Datos de PostgreSQL en el volumen EBS
/dev/nvme1n1 /data  xfs
48M	/data/postgres
== Consumo de recursos
NAME                CPU %     MEM USAGE / LIMIT
mesalibre-nginx-1   0.00%     4.164MiB / 1.865GiB
mesalibre-web-1     0.01%     117.3MiB / 1.865GiB
mesalibre-db-1      0.00%     34.23MiB / 1.865GiB
== Disco
/dev/nvme0n1p1   16G  3.8G   13G  24% /
/dev/nvme1n1     10G  153M  9.8G   2% /data
== Archivos de secretos en disco (.env) bajo /opt/mesalibre
ninguno
== Migraciones aplicadas
reservas.0001_initial
reservas.0002_turno_cerrado_en
```

## 4. Recuperación y persistencia tras reiniciar la EC2

Prueba manual (`aws ec2 reboot-instances`), 2 de diciembre de 2026:

```
antes:   turnos en BD = 2                              04:46:39
reboot-instances
readyz OK a los 29 s del reinicio: {"estado": "ok", "bd": "ok"}
después: turnos en BD = 2                              04:47:16
contenedores tras el arranque:
  mesalibre-nginx-1 Up 10 seconds
  mesalibre-web-1   Up 10 seconds (health: starting)
  mesalibre-db-1    Up 10 seconds (healthy)
```

Los servicios volvieron solos (`restart: unless-stopped` y Docker habilitado
al arrancar) y los datos de PostgreSQL persistieron en el volumen EBS.

## 5. Caso de la ficha contra la URL pública (HTTPS)

`BASE_URL=https://<IP_PUBLICA_EC2> CURL_OPTS=-k bash scripts/ficha_api.sh`

```
✔ crear turno (HTTP) = 201
✔ Ana = CONFIRMADA · ✔ Bruno = CONFIRMADA · ✔ Camila = EN_ESPERA
✔ 1ª cancelación (HTTP) = 200 · ✔ 2ª cancelación idempotente (HTTP) = 200
✔ Camila tras la cancelación = CONFIRMADA · ✔ último evento de Camila = CUPO_REASIGNADO
✔ 1er retiro (HTTP) = 200 · ✔ 2º retiro idempotente (HTTP) = 200
✔ entregados = 1 · ✔ pendientes de retiro = 1 · ✔ cupos libres = 0 · ✔ en espera = 0
✔ reasignaciones = 1 · ✔ invariante = true
RESULTADO: OK
```
