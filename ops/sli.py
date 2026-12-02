"""Calcula los SLI de la aplicación desde el log de acceso de Nginx (Fase 5b).

Métricas derivadas de logs: no requieren otro servicio (Prometheus, CloudWatch)
en el sandbox. Lee el formato ``principal`` de ``nginx/nginx.prod.conf``:

    <ip> [<fecha>] "<método> <ruta> HTTP/x" <estado> <bytes> rt=<s> urt=<s> upstream=<ip:puerto> rid=<id>

SLI (sobre peticiones a /api/ y páginas; se excluyen /healthz, /readyz y /static/):

- Disponibilidad: % de peticiones sin respuesta 5xx.      SLO ≥ 99,5 %
- Latencia: % de peticiones atendidas en menos de 300 ms. SLO ≥ 95 %
  Excluye la emisión de credenciales (/api/v1/auth/token/, /accounts/login/):
  el hash PBKDF2 de la contraseña es lento A PROPÓSITO (≈0,5 s en la t3.small)
  para frenar la fuerza bruta. Esas rutas sí cuentan para la disponibilidad.

Uso (en la EC2, o con el log copiado):
    docker compose -p mesalibre logs nginx --no-log-prefix --since 1h | python3 ops/sli.py
    ... | python3 ops/sli.py --por-minuto       # serie para ver un incidente

Alerta (``--alertar``): si en la ventana leída se incumple algún SLO, escribe
una línea ``ALERTA ...`` en stderr y termina con código 2. Pensado para cron
en la EC2 (ver docs/operacion/README.md §6), p. ej. cada 5 minutos sobre los
últimos 5 minutos, con un mínimo de peticiones para no alertar por ruido.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime

SLO_DISPONIBILIDAD = 99.5
SLO_LATENCIA = 95.0
UMBRAL_S = 0.300

LINEA = re.compile(
    r'\[(?P<fecha>[^\]]+)\] "(?P<metodo>[A-Z]+) (?P<ruta>\S+)[^"]*" (?P<estado>\d{3}) \d+ '
    r"rt=(?P<rt>[\d.]+) urt=\S+ upstream=(?P<upstream>\S*)"
)
EXCLUIDAS = ("/healthz", "/readyz", "/static/")
SIN_SLO_LATENCIA = ("/api/v1/auth/token/", "/accounts/login/")


def percentil(valores, p):
    if not valores:
        return None
    v = sorted(valores)
    return v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))]


def calcular(registros):
    total = len(registros)
    if not total:
        return {"peticiones": 0}
    errores = sum(1 for r in registros if r["estado"] >= 500)
    con_slo = [r for r in registros if not r["ruta"].startswith(SIN_SLO_LATENCIA)] or registros
    rapidas = sum(1 for r in con_slo if r["rt"] < UMBRAL_S)
    tiempos = [r["rt"] * 1000 for r in con_slo]
    disp = 100 * (total - errores) / total
    lat = 100 * rapidas / len(con_slo)
    presupuesto = total * (100 - SLO_DISPONIBILIDAD) / 100
    return {
        "peticiones": total,
        "errores_5xx": errores,
        "disponibilidad_pct": round(disp, 3),
        "slo_disponibilidad_ok": disp >= SLO_DISPONIBILIDAD,
        "bajo_300ms_pct": round(lat, 2),
        "slo_latencia_ok": lat >= SLO_LATENCIA,
        "p95_ms": round(percentil(tiempos, 95), 1),
        "p99_ms": round(percentil(tiempos, 99), 1),
        "presupuesto_error_consumido_pct": round(100 * errores / presupuesto, 1) if presupuesto else None,
        "codigos": dict(sorted(Counter(str(r["estado"]) for r in registros).items())),
        "por_replica": dict(Counter(r["upstream"] or "nginx" for r in registros)),
    }


def leer(flujo):
    for linea in flujo:
        m = LINEA.search(linea)
        if not m or m["ruta"].startswith(EXCLUIDAS):
            continue
        yield {
            "ruta": m["ruta"],
            "minuto": datetime.strptime(m["fecha"], "%d/%b/%Y:%H:%M:%S %z").strftime("%H:%M"),
            "estado": int(m["estado"]),
            "rt": float(m["rt"]),
            "upstream": m["upstream"],
        }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("archivo", nargs="?", help="log de Nginx (por defecto, stdin)")
    p.add_argument("--por-minuto", action="store_true", help="añade la serie minuto a minuto")
    p.add_argument("--alertar", action="store_true", help="código 2 y línea ALERTA si se incumple un SLO")
    p.add_argument("--minimo", type=int, default=20, help="peticiones mínimas para evaluar la alerta")
    a = p.parse_args()
    flujo = open(a.archivo, encoding="utf-8") if a.archivo else sys.stdin  # noqa: SIM115
    registros = list(leer(flujo))
    salida = {"slo": {"disponibilidad_pct": SLO_DISPONIBILIDAD, "bajo_300ms_pct": SLO_LATENCIA}, **calcular(registros)}
    if a.por_minuto:
        grupos = defaultdict(list)
        for r in registros:
            grupos[r["minuto"]].append(r)
        salida["por_minuto"] = {
            m: {k: v for k, v in calcular(g).items() if k in ("peticiones", "errores_5xx", "disponibilidad_pct", "p95_ms")}
            for m, g in grupos.items()
        }
    json.dump(salida, sys.stdout, indent=2, ensure_ascii=False)
    print()
    if a.alertar and salida["peticiones"] >= a.minimo:
        fallas = []
        if not salida["slo_disponibilidad_ok"]:
            fallas.append(f"disponibilidad {salida['disponibilidad_pct']} % < {SLO_DISPONIBILIDAD} %")
        if not salida["slo_latencia_ok"]:
            fallas.append(f"bajo 300 ms {salida['bajo_300ms_pct']} % < {SLO_LATENCIA} %")
        if fallas:
            print(f"ALERTA SLO ({salida['peticiones']} peticiones): " + "; ".join(fallas), file=sys.stderr)
            sys.exit(2)


if __name__ == "__main__":
    main()
