"""Calcula los SLI de la aplicación desde el log de acceso de Nginx (Fase 5b).

Métricas derivadas de logs: no requieren otro servicio (Prometheus, CloudWatch)
en el sandbox. Lee el formato ``principal`` de ``nginx/nginx.prod.conf``:

    <ip> [<fecha>] "<método> <ruta> HTTP/x" <estado> <bytes> rt=<s> urt=<s> upstream=<ip:puerto> rid=<id>

SLI (sobre peticiones a /api/ y páginas; se excluyen /healthz, /readyz y /static/):

- Disponibilidad: % de peticiones sin respuesta 5xx.      SLO ≥ 99,5 %
- Latencia: % de peticiones atendidas en menos de 300 ms. SLO ≥ 95 %

Uso (en la EC2, o con el log copiado):
    docker compose -p mesalibre logs nginx --no-log-prefix --since 1h | python3 ops/sli.py
    ... | python3 ops/sli.py --por-minuto       # serie para ver un incidente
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
    rapidas = sum(1 for r in registros if r["rt"] < UMBRAL_S)
    tiempos = [r["rt"] * 1000 for r in registros]
    disp = 100 * (total - errores) / total
    lat = 100 * rapidas / total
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
            "minuto": datetime.strptime(m["fecha"], "%d/%b/%Y:%H:%M:%S %z").strftime("%H:%M"),
            "estado": int(m["estado"]),
            "rt": float(m["rt"]),
            "upstream": m["upstream"],
        }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("archivo", nargs="?", help="log de Nginx (por defecto, stdin)")
    p.add_argument("--por-minuto", action="store_true", help="añade la serie minuto a minuto")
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


if __name__ == "__main__":
    main()
