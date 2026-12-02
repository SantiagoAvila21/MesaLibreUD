"""Construye la tabla de resultados del ensayo a partir de los datos crudos.

    python carga/resumen.py docs/escalamiento/datos > docs/escalamiento/RESULTADOS.md
"""
import csv
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SLO_P95_MS = 300
SLO_ERRORES = 0.01


def stats(ruta):
    """CPU (% de 1 vCPU; la EC2 tiene 2 → máximo 200 %) y memoria por grupo de contenedores."""
    por_muestra = {}
    for fila in csv.reader(ruta.open(encoding="utf-8")):
        if len(fila) < 4:
            continue
        ts, nombre, cpu, mem = fila[0], fila[1], fila[2], fila[3]
        grupo = "web" if "-web-" in nombre else "db" if "-db-" in nombre else "nginx" if "-nginx-" in nombre else None
        if not grupo:
            continue
        m = re.match(r"([\d.]+)(\w+)", mem.split("/")[0].strip())
        mib = float(m.group(1)) * {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024, "B": 1 / 1048576}.get(m.group(2), 1)
        d = por_muestra.setdefault(ts, {}).setdefault(grupo, [0.0, 0.0])
        d[0] += float(cpu.rstrip("%"))
        d[1] += mib
    res = {}
    for grupo in ("web", "db", "nginx"):
        cpus = [m[grupo][0] for m in por_muestra.values() if grupo in m]
        mems = [m[grupo][1] for m in por_muestra.values() if grupo in m]
        if cpus:
            res[grupo] = {"cpu_prom": sum(cpus) / len(cpus), "cpu_max": max(cpus), "mem_max": max(mems)}
    res["muestras"] = len(por_muestra)
    return res


def distribucion(ruta):
    filas = [linea.split() for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]
    filas = [f for f in filas if len(f) == 2 and f[1] != "upstream="]  # respuestas del propio Nginx
    total = sum(int(n) for n, _ in filas) or 1
    return ", ".join(f"{u.split('=')[1]}: {int(n)} ({int(n) * 100 / total:.0f} %)" for n, u in filas)


def main(carpeta):
    carpeta = Path(carpeta)
    ejecuciones = sorted(
        (p for p in carpeta.glob("r*-*.json") if "." not in p.stem),  # excluye *.invariante.json
        key=lambda p: (p.stem.split("-")[0], p.stem.endswith("alto")),
    )
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    print("# Resultados del ensayo de escalamiento")
    print()
    print("> Generado con `bash carga/ejecutar_ensayo.sh` (tabla: `carga/resumen.py`). Datos crudos en [`datos/`](datos/).")
    print()
    print(f"- Fecha: {datetime.now().astimezone().isoformat(timespec='minutes')} · commit del código de ensayo: `{commit}`")
    print(f"- Objetivo (SLO): p95 < {SLO_P95_MS} ms en lecturas y escrituras, y errores < {SLO_ERRORES:.0%}.")
    print("- Recurso variado: réplicas de `web` (1 → 2), 2 workers de Gunicorn cada una; misma EC2 t3.small (2 vCPU) y misma base.")
    print()
    print("| Capacidad | Carga (op/s objetivo) | op/s logradas | p95 total (ms) | p95 lectura | p95 escritura | Errores | Iter. perdidas | CPU web prom/máx | CPU db prom/máx | Mem web máx | SLO | Invariante (máx historial ≤ cupos) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    detalle = []
    for j in ejecuciones:
        d = json.loads(j.read_text(encoding="utf-8"))
        et = d["etiqueta"]
        st = stats(carpeta / f"{et}.stats.csv") if (carpeta / f"{et}.stats.csv").exists() else {}
        inv = json.loads((carpeta / f"{et}.invariante.json").read_text(encoding="utf-8") or "[]")
        inv_ok = all(t["cumple_final"] and t["cumple_historial"] for t in inv)
        maximo = max((t["maximo_ocupados_historial"] for t in inv), default=0)
        cupos = max((t["cupos"] for t in inv), default=0)
        slo = (
            (d["p95_lectura_ms"] or 0) < SLO_P95_MS
            and (d["p95_escritura_ms"] or 0) < SLO_P95_MS
            and (d["tasa_errores"] or 0) < SLO_ERRORES
        )
        w, b = st.get("web", {}), st.get("db", {})
        replicas = et.split("-")[0][1:]
        print(
            f"| {replicas} réplica(s) web | {et.split('-')[1]} · {d['tasa_objetivo']} | {d['ops_por_segundo']:.1f} "
            f"| {d['p95_ms']:.0f} | {d['p95_lectura_ms']:.0f} | {d['p95_escritura_ms']:.0f} "
            f"| {d['tasa_errores'] * 100:.2f} % | {d['iteraciones_perdidas']:.0f} "
            f"| {w.get('cpu_prom', 0):.0f} % / {w.get('cpu_max', 0):.0f} % | {b.get('cpu_prom', 0):.0f} % / {b.get('cpu_max', 0):.0f} % "
            f"| {w.get('mem_max', 0):.0f} MiB | {'✅' if slo else '❌'} | {'✅' if inv_ok else '❌'} {maximo} ≤ {cupos} |"
        )
        dist = carpeta / f"{et}.distribucion.txt"
        detalle.append(
            f"- **{et}**: {d['peticiones']:.0f} peticiones, mediana {d['mediana_ms']:.0f} ms, p99 {d['p99_ms']:.0f} ms, "
            f"409 de negocio {d['conflictos_409'] or 0:.0f}; reparto Nginx → {distribucion(dist) if dist.exists() else 'n/d'}; "
            f"turnos verificados {len(inv)}, reasignaciones {sum(t['reasignaciones'] for t in inv)}, "
            f"eventos {sum(t['eventos'] for t in inv)}; muestras de recursos {st.get('muestras', 0)}."
        )
    print()
    print("CPU en % de un vCPU (la instancia tiene 2: máximo 200 %). Iter. perdidas = operaciones que k6 no pudo lanzar "
          "porque no había usuarios virtuales libres (señal de saturación).")
    print()
    print("## Detalle por ejecución")
    print()
    print("\n".join(detalle))
    ficha = carpeta / "ficha_posterior.txt"
    if ficha.exists():
        ultima = ficha.read_text(encoding="utf-8").strip().splitlines()[-1]
        print()
        print(f"## Comprobación funcional posterior\n\n`scripts/ficha_api.sh` contra la URL pública tras el ensayo: **{ultima}**")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # consola de Windows (cp1252)
    main(sys.argv[1])
