# Despliegue desde un clon limpio (Fase 6)

Requisito: un evaluador parte de un clon limpio y, siguiendo el README, crea el
entorno, despliega y opera una reserva. Se probó dos veces en el sandbox del
2 de diciembre de 2026:

1. **Desde cero.** El sandbox nuevo no tenía la EC2, el security group ni el
   estado local (`deploy/aws/.estado.env` borrado). `bash deploy/aws/aprovisionar.sh`
   creó el security group, lanzó la EC2 `t3.small` con su volumen EBS cifrado
   e instaló Docker. Luego `desplegar.sh` publicó la aplicación. Los parámetros
   de SSM ya existían en la cuenta del laboratorio y se reutilizaron.
2. **Clon limpio.** `git clone` de la rama en una carpeta nueva, sin archivos
   ignorados ni estado local. El aprovisionamiento es idempotente (reutiliza
   la EC2 por etiquetas); después se desplegó **la copia limpia del commit**
   (`git archive`) y se ejecutó la ficha contra la URL pública.

Salida del paso 2 (saneada: sin IP, ID de cuenta ni usuario del laboratorio):

```
## clon: a997372 (2026-12-02T21:48:39Z)
[aprovisionar] Identidad: arn:aws:sts::<AWS_ACCOUNT_ID>:assumed-role/voclabs/<IAM_USER_O_ROL>
[aprovisionar] VPC y subred pública encontradas; llave mesalibre-llave disponible; perfil IAM: ninguno (sin iam:PassRole).
[aprovisionar] Secreto /mesalibre/db/password ya existe (se conserva).
[aprovisionar] Secreto /mesalibre/django/secret_key ya existe (se conserva).
[aprovisionar] Regla SSH para tu IP ya existía.
[aprovisionar] Instancia mesalibre-app ya existe (se reutiliza).
[aprovisionar] Estado guardado en deploy/aws/.estado.env
[aprovisionar] Esperando a que el user-data instale Docker (2–4 min)...
[aprovisionar] Instancia lista: Docker version 25.0.14, build 0bab007 5.8.1 /dev/nvme1n1     10G  169M  9.8G   2% /data 
[aprovisionar] Siguiente paso: bash deploy/aws/desplegar.sh
[desplegar] Copiando el commit a997372d49c0 (git archive) a la instancia...
[desplegar] Leyendo secretos de SSM y desplegando (en memoria, vía stdin)...
[deploy] Construyendo la imagen en la instancia: mesalibre-web:a997372d49c0
[deploy] Listo: https://<IP>/  (versión a997372d49c0, réplicas web=2)
[desplegar] Verificación externa:
  HTTP  /healthz -> 200
  HTTP  /        -> 301 (redirige a HTTPS)
  HTTPS /readyz  -> {"estado": "ok", "bd": "ok"}
[desplegar] Aplicación: https://<IP>/  (certificado autofirmado: el navegador pedirá aceptar el riesgo)
RESULTADO: OK (turno #5)
```

Comandos (Git Bash en Windows 10, o Linux/macOS; AWS CLI v1 o v2):

```bash
git clone <url-del-repositorio> MesaLibreUD && cd MesaLibreUD
export AWS_PROFILE=<perfil-con-credenciales-del-sandbox>    # aws configure --profile ...
bash deploy/aws/aprovisionar.sh
ESCALA=2 bash deploy/aws/desplegar.sh
BASE_URL=https://<IP_PUBLICA_EC2> CURL_OPTS=-k bash scripts/ficha_api.sh   # RESULTADO: OK
```
