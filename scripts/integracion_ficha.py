#!/usr/bin/env python
"""Prueba de integración reproducible: la ficha contra un servidor HTTP real.

Para cada modo levanta ``manage.py runserver`` apuntando a una base de datos,
ejecuta el caso de la ficha por la API ``/api/v1/`` y verifica el resultado
con una consulta SQL parametrizada (``scripts/sql/verificar_ficha.sql``):

- ``migrada``: la base de desarrollo (POSTGRES_DB) tras ``migrate``; puede
  contener datos previos (se usa un turno nuevo en una fecha única).
- ``limpia``: una base NUEVA creada para la prueba, inicializada solo con las
  migraciones del proyecto y los usuarios demo; se elimina al terminar
  (salvo ``--conservar``).

Guarda como evidencia (``--salida``): datos de entrada, cada petición/respuesta
HTTP (con el token ocultado), la consulta SQL con su resultado, las migraciones
aplicadas y un RESUMEN.md que compara ambos modos.

Uso (desde la raíz del repo, con el PostgreSQL de desarrollo en marcha):
    python scripts/integracion_ficha.py                     # ambos modos
    python scripts/integracion_ficha.py --modo limpia --conservar

Variables de entorno: POSTGRES_HOST/PORT/USER/PASSWORD/DB (por defecto las de
desarrollo: 127.0.0.1:5433, mesalibre/mesalibre/mesalibre).
"""
import argparse
import json
import os
import random
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import psycopg

RAIZ = Path(__file__).resolve().parent.parent
SQL = (RAIZ / "scripts" / "sql" / "verificar_ficha.sql").read_text(encoding="utf-8")
ESPERADO = {
    "http": [201, 201, 201, 200, 200, 200, 200],
    "estados_solicitud": ["CONFIRMADA", "CONFIRMADA", "EN_ESPERA"],
    "camila_tras_cancelar": "CONFIRMADA",
    "ultimo_evento_camila": "CUPO_REASIGNADO",
    "tablero": {"entregados": 1, "pendientes_retiro": 1, "cupos_libres": 0, "en_espera": 0, "reasignaciones": 1, "cumple_invariante": True},
    "sql": {"reasignaciones": 1, "entregas": 1, "pendientes": 1, "en_espera": 0, "libres": 0, "estado_camila": "CONFIRMADA"},
}
USUARIOS = {"admin": "admin123", "personal": "personal123", "ana": "demo12345", "bruno": "demo12345", "camila": "demo12345"}


def conf_bd(nombre=None):
    return {
        "host": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        "port": int(os.environ.get("POSTGRES_PORT", "5433")),
        "user": os.environ.get("POSTGRES_USER", "mesalibre"),
        "password": os.environ.get("POSTGRES_PASSWORD", "mesalibre"),
        "dbname": nombre or os.environ.get("POSTGRES_DB", "mesalibre"),
    }


def manage(*args, env):
    r = subprocess.run([sys.executable, "manage.py", *args], cwd=RAIZ, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"manage.py {' '.join(args)} falló:\n{r.stdout}\n{r.stderr}")
    return r.stdout


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


class ClienteHTTP:
    """Cliente mínimo (stdlib) que registra cada intercambio como evidencia."""

    def __init__(self, base):
        self.base = base.rstrip("/")
        self.intercambios = []

    def llamar(self, metodo, ruta, *, token=None, json_body=None, form=None, etiqueta=""):
        cabeceras = {"Accept": "application/json"}
        datos = None
        if token:
            cabeceras["Authorization"] = f"Token {token}"
        if json_body is not None:
            datos = json.dumps(json_body).encode()
            cabeceras["Content-Type"] = "application/json"
        elif form is not None:
            datos = urllib.parse.urlencode(form).encode()
            cabeceras["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(self.base + ruta, data=datos, method=metodo, headers=cabeceras)
        inicio = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                codigo, cuerpo = resp.status, resp.read()
        except urllib.error.HTTPError as err:
            codigo, cuerpo = err.code, err.read()
        ms = round((time.perf_counter() - inicio) * 1000, 1)
        cuerpo_json = json.loads(cuerpo) if cuerpo else None
        self.intercambios.append(
            {
                "paso": etiqueta,
                "peticion": {
                    "metodo": metodo,
                    "ruta": ruta,
                    "autorizacion": "Token ***" if token else None,
                    "cuerpo": {**form, "password": "***"} if form else json_body,
                },
                "respuesta": {"codigo": codigo, "cuerpo": {"token": "***"} if ruta.endswith("/auth/token/") and codigo == 200 else cuerpo_json},
                "ms": ms,
            }
        )
        return codigo, cuerpo_json


def ejecutar_ficha(base_url):
    http = ClienteHTTP(base_url)
    tokens = {}
    for usuario, clave in USUARIOS.items():
        codigo, cuerpo = http.llamar("POST", "/api/v1/auth/token/", form={"username": usuario, "password": clave}, etiqueta=f"token {usuario}")
        if codigo != 200:
            raise RuntimeError(f"No se obtuvo token para {usuario}: {codigo} {cuerpo}")
        tokens[usuario] = cuerpo["token"]

    # Turno nuevo de 2 cupos en una fecha futura única (la BD puede tener datos previos).
    for _ in range(10):
        fecha = date.today() + timedelta(days=random.randint(400, 4000))
        entrada_turno = {"fecha": fecha.isoformat(), "hora": f"{random.randint(8, 17):02d}:{random.randint(0, 59):02d}", "cupos_totales": 2}
        codigo, turno = http.llamar("POST", "/api/v1/turnos/", token=tokens["admin"], json_body=entrada_turno, etiqueta="crear turno (2 cupos)")
        if codigo == 201:
            break
    else:
        raise RuntimeError("No se pudo crear el turno de prueba")
    t = turno["id"]

    sol = {}
    codigos = []
    for nombre in ("ana", "bruno", "camila"):
        codigo, r = http.llamar("POST", f"/api/v1/turnos/{t}/solicitudes/", token=tokens[nombre], etiqueta=f"solicitud de {nombre.title()}")
        codigos.append(codigo)
        sol[nombre] = r
    for i in (1, 2):
        codigo, _ = http.llamar("POST", f"/api/v1/reservas/{sol['ana']['id']}/cancelar/", token=tokens["ana"], etiqueta=f"cancelar Ana ({i}ª vez)")
        codigos.append(codigo)
    _, camila = http.llamar("GET", f"/api/v1/reservas/{sol['camila']['id']}/", token=tokens["camila"], etiqueta="estado e historial de Camila")
    for i in (1, 2):
        codigo, _ = http.llamar("POST", f"/api/v1/reservas/{sol['bruno']['id']}/retiro/", token=tokens["personal"], etiqueta=f"retiro de Bruno ({i}ª vez)")
        codigos.append(codigo)
    _, tablero = http.llamar("GET", f"/api/v1/turnos/{t}/tablero/", token=tokens["personal"], etiqueta="tablero del turno")

    obtenido = {
        "http": codigos,
        "estados_solicitud": [sol[n]["estado"] for n in ("ana", "bruno", "camila")],
        "camila_tras_cancelar": camila["estado"],
        "ultimo_evento_camila": camila["historial"][-1]["tipo"],
        "cupo_liberado_por_reserva_de_ana": camila["historial"][-1]["reserva_relacionada"] == sol["ana"]["id"],
        "tablero": {k: tablero[k] for k in ESPERADO["tablero"]},
    }
    entrada = {
        "usuarios": list(USUARIOS),
        "turno": {"id": t, **entrada_turno},
        "orden_de_solicitudes": ["Ana", "Bruno", "Camila"],
        "operaciones": ["cancelar Ana ×2", "retiro de Bruno ×2", "consultar tablero"],
    }
    return entrada, obtenido, http.intercambios, t


def verificar_sql(nombre_bd, turno_id):
    with psycopg.connect(**conf_bd(nombre_bd)) as con, con.cursor() as cur:
        cur.execute(SQL, {"t": turno_id})
        cols = [c.name for c in cur.description]
        resultado = dict(zip(cols, cur.fetchone(), strict=True))
        cur.execute("SELECT app, name FROM django_migrations WHERE app = 'reservas' ORDER BY id")
        migraciones = [f"{a}.{n}" for a, n in cur.fetchall()]
        cur.execute("SELECT count(*) FROM reservas_turno")
        turnos_en_bd = cur.fetchone()[0]
    return resultado, migraciones, turnos_en_bd


def esperar_servidor(url, proceso, segundos=40):
    fin = time.time() + segundos
    while time.time() < fin:
        if proceso.poll() is not None:
            raise RuntimeError("El servidor terminó antes de estar listo")
        try:
            with urllib.request.urlopen(url + "/readyz", timeout=2) as r:
                if r.status == 200:
                    return
        except (urllib.error.URLError, ConnectionError):
            time.sleep(0.5)
    raise RuntimeError("El servidor no respondió /readyz a tiempo")


def correr_modo(modo, puerto, salida, conservar):
    nombre_bd = conf_bd()["dbname"] if modo == "migrada" else f"mesalibre_limpia_{datetime.now():%Y%m%d%H%M%S}"
    env = {**os.environ, "POSTGRES_DB": nombre_bd, "DJANGO_DEBUG": "false", "DRF_THROTTLE_AUTH": "1000/min"}
    env.setdefault("POSTGRES_HOST", conf_bd()["host"])
    env.setdefault("POSTGRES_PORT", str(conf_bd()["port"]))

    if modo == "limpia":
        with psycopg.connect(**conf_bd("postgres"), autocommit=True) as con:
            con.execute(f'CREATE DATABASE "{nombre_bd}"')
    print(f"[{modo}] BD = {nombre_bd}")
    try:
        manage("migrate", "--noinput", env=env)
        manage("crear_datos_demo", env=env)
        servidor = subprocess.Popen(
            [sys.executable, "manage.py", "runserver", f"127.0.0.1:{puerto}", "--noreload"],
            cwd=RAIZ, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        base = f"http://127.0.0.1:{puerto}"
        try:
            esperar_servidor(base, servidor)
            entrada, obtenido, intercambios, turno_id = ejecutar_ficha(base)
        finally:
            servidor.terminate()
            servidor.wait(timeout=15)
        sql, migraciones, turnos_en_bd = verificar_sql(nombre_bd, turno_id)
    finally:
        if modo == "limpia" and not conservar:
            with psycopg.connect(**conf_bd("postgres"), autocommit=True) as con:
                con.execute(f'DROP DATABASE IF EXISTS "{nombre_bd}" WITH (FORCE)')

    obtenido["sql"] = sql
    comparables = {k: obtenido[k] for k in ESPERADO}
    ok = comparables == ESPERADO and obtenido["cupo_liberado_por_reserva_de_ana"]
    evidencia = {
        "modo": modo,
        "base_de_datos": {"nombre": nombre_bd, "migraciones_reservas": migraciones, "turnos_en_bd": turnos_en_bd, "eliminada_al_final": modo == "limpia" and not conservar},
        "entrada": entrada,
        "esperado": ESPERADO,
        "obtenido": obtenido,
        "resultado": "OK" if ok else "FALLO",
        "consulta_sql": SQL,
        "intercambios_http": intercambios,
    }
    escribir_evidencia(salida / modo, evidencia)
    print(f"[{modo}] resultado: {evidencia['resultado']}")
    return evidencia


def escribir_evidencia(carpeta, ev):
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "evidencia.json").write_text(json.dumps(ev, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = [
        f"# Evidencia de integración — BD {ev['modo']}",
        "",
        f"- Base de datos: `{ev['base_de_datos']['nombre']}` (turnos existentes al verificar: {ev['base_de_datos']['turnos_en_bd']})",
        f"- Migraciones aplicadas (reservas): {', '.join(ev['base_de_datos']['migraciones_reservas'])}",
        f"- Turno de prueba: #{ev['entrada']['turno']['id']} · {ev['entrada']['turno']['fecha']} {ev['entrada']['turno']['hora']} · 2 cupos",
        f"- **Resultado: {ev['resultado']}**",
        "",
        "## Esperado vs. obtenido",
        "",
        "| Verificación | Esperado | Obtenido |",
        "|---|---|---|",
    ]
    for k, v in ev["esperado"].items():
        md.append(f"| {k} | `{json.dumps(v, ensure_ascii=False)}` | `{json.dumps(ev['obtenido'][k], ensure_ascii=False)}` |")
    md += [
        f"| cupo de Camila liberado por la reserva de Ana | `true` | `{json.dumps(ev['obtenido']['cupo_liberado_por_reserva_de_ana'])}` |",
        "",
        "## Consulta SQL verificada (parámetro t = id del turno)",
        "",
        "```sql",
        ev["consulta_sql"].strip(),
        "```",
        "",
        f"Resultado: `{json.dumps(ev['obtenido']['sql'], ensure_ascii=False)}`",
        "",
        "## Peticiones y respuestas HTTP",
        "",
    ]
    for i, x in enumerate(ev["intercambios_http"], start=1):
        p, r = x["peticion"], x["respuesta"]
        md += [
            f"### {i}. {x['paso']} — `{p['metodo']} {p['ruta']}` → **{r['codigo']}** ({x['ms']} ms)",
            "",
        ]
        if p["cuerpo"] is not None:
            md += ["Petición:", "```json", json.dumps(p["cuerpo"], ensure_ascii=False, indent=2), "```"]
        md += ["Respuesta:", "```json", json.dumps(r["cuerpo"], ensure_ascii=False, indent=2), "```", ""]
    (carpeta / "evidencia.md").write_text("\n".join(md), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modo", choices=["migrada", "limpia", "ambas"], default="ambas")
    ap.add_argument("--puerto", type=int, default=8770)
    ap.add_argument("--salida", default="docs/pruebas/evidencias/integracion")
    ap.add_argument("--conservar", action="store_true", help="No borrar la BD limpia al terminar.")
    args = ap.parse_args()

    salida = (RAIZ / args.salida).resolve()
    modos = ["migrada", "limpia"] if args.modo == "ambas" else [args.modo]
    resultados = [correr_modo(m, args.puerto, salida, args.conservar) for m in modos]

    comparar = lambda ev: {k: ev["obtenido"][k] for k in ESPERADO}  # noqa: E731
    iguales = len(resultados) < 2 or comparar(resultados[0]) == comparar(resultados[1])
    todo_ok = all(r["resultado"] == "OK" for r in resultados) and iguales
    resumen = [
        "# Resumen de la prueba de integración (ficha por HTTP)",
        "",
        "> Generado con `python scripts/integracion_ficha.py`. No editar a mano.",
        "",
        f"- Versión evaluada: `{git('rev-parse', 'HEAD')}` (rama `{git('rev-parse', '--abbrev-ref', 'HEAD')}`)",
        f"- Fecha: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- Árbol limpio: {'sí' if not [linea for linea in git('status', '--porcelain').splitlines() if 'docs/pruebas/' not in linea] else 'no'}",
        "",
        "| Modo | Base de datos | Migraciones | Turno | HTTP | Tablero (E/P/L/Esp/Reasig) | SQL (reasig/entregas/pend/espera/libres/Camila) | Resultado |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in resultados:
        tb, sq = r["obtenido"]["tablero"], r["obtenido"]["sql"]
        resumen.append(
            f"| [{r['modo']}]({r['modo']}/evidencia.md) | `{r['base_de_datos']['nombre']}` | {len(r['base_de_datos']['migraciones_reservas'])} | "
            f"#{r['entrada']['turno']['id']} | {r['obtenido']['http']} | "
            f"{tb['entregados']}/{tb['pendientes_retiro']}/{tb['cupos_libres']}/{tb['en_espera']}/{tb['reasignaciones']} | "
            f"{sq['reasignaciones']}/{sq['entregas']}/{sq['pendientes']}/{sq['en_espera']}/{sq['libres']}/{sq['estado_camila']} | **{r['resultado']}** |"
        )
    resumen += [
        "",
        f"**Mismo resultado en ambos modos: {'sí' if iguales else 'NO'}** · **Veredicto: {'OK' if todo_ok else 'FALLO'}**",
        "",
    ]
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "RESUMEN.md").write_text("\n".join(resumen), encoding="utf-8")
    print(f"Resumen: {salida / 'RESUMEN.md'} -> {'OK' if todo_ok else 'FALLO'}")
    sys.exit(0 if todo_ok else 1)


if __name__ == "__main__":
    main()
