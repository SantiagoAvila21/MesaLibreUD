"""Sonda de disponibilidad (Fase 5b): consulta la aplicación cada INTERVALO segundos.

Mide, desde fuera, lo que ve un usuario durante un fallo controlado:

- ``healthz``: el proceso web responde (vida, no toca la base).
- ``readyz``: la base de datos responde (disponibilidad).
- ``api``: lectura real autenticada ``GET /api/v1/turnos/`` (si hay ``--token``).

Escribe un CSV (``ts_iso,segundo,objetivo,estado,ms``) y al final imprime un
resumen JSON por objetivo: disponibilidad, interrupción más larga y cuándo
empezó y terminó. Solo usa la biblioteca estándar.

    python ops/sonda.py --url https://<IP> --segundos 120 --csv sonda.csv [--token T]
"""
import argparse
import csv
import json
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime


def contexto_tls():
    # El sandbox usa un certificado autofirmado para la IP: se cifra, pero no se
    # valida la identidad (la sonda es nuestra y solo hace lecturas).
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def consultar(url, token, ctx, timeout):
    # La URL la fija el operador (--url https://...), no un usuario: B310/S310 no aplica.
    req = urllib.request.Request(url, headers={"Authorization": f"Token {token}"} if token else {})  # noqa: S310
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:  # noqa: S310  # nosec B310
            estado = r.status
    except urllib.error.HTTPError as e:
        estado = e.code
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
        estado = 0  # sin respuesta (conexión rechazada, timeout...)
    return estado, round((time.perf_counter() - inicio) * 1000, 1)


def resumir(filas, intervalo):
    resumen = {}
    for objetivo in dict.fromkeys(f["objetivo"] for f in filas):
        serie = [f for f in filas if f["objetivo"] == objetivo]
        ok = [f["estado"] == 200 for f in serie]
        caidas, inicio = [], None
        for f, bien in zip(serie, ok, strict=True):
            if not bien and inicio is None:
                inicio = f
            if bien and inicio is not None:
                caidas.append((inicio["segundo"], f["segundo"]))
                inicio = None
        if inicio is not None:
            caidas.append((inicio["segundo"], serie[-1]["segundo"] + intervalo))
        mayor = max(caidas, key=lambda c: c[1] - c[0], default=None)
        resumen[objetivo] = {
            "muestras": len(serie),
            "disponibilidad_pct": round(100 * sum(ok) / len(ok), 2),
            "interrupciones": len(caidas),
            "interrupcion_mas_larga_s": round(mayor[1] - mayor[0], 1) if mayor else 0,
            "desde_s": mayor[0] if mayor else None,
            "hasta_s": mayor[1] if mayor else None,
            "codigos": {str(c): sum(1 for f in serie if f["estado"] == c) for c in sorted({f["estado"] for f in serie})},
        }
    return resumen


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", required=True, help="URL base, p. ej. https://<IP>")
    p.add_argument("--segundos", type=float, default=60)
    p.add_argument("--intervalo", type=float, default=1.0)
    p.add_argument("--timeout", type=float, default=2.0)
    p.add_argument("--token", default="")
    p.add_argument("--csv", required=True)
    a = p.parse_args()

    base = a.url.rstrip("/")
    objetivos = {"healthz": f"{base}/healthz", "readyz": f"{base}/readyz"}
    if a.token:
        objetivos["api"] = f"{base}/api/v1/turnos/"
    ctx, filas, t0 = contexto_tls(), [], time.monotonic()
    with open(a.csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ts_iso", "segundo", "objetivo", "estado", "ms"])
        while (seg := time.monotonic() - t0) < a.segundos:
            for nombre, url in objetivos.items():
                estado, ms = consultar(url, a.token if nombre == "api" else "", ctx, a.timeout)
                fila = {"segundo": round(seg, 1), "objetivo": nombre, "estado": estado, "ms": ms}
                filas.append(fila)
                w.writerow([datetime.now(UTC).isoformat(timespec="milliseconds"), fila["segundo"], nombre, estado, ms])
            fh.flush()
            time.sleep(max(0.0, a.intervalo - (time.monotonic() - t0 - seg)))
    json.dump(resumir(filas, a.intervalo), sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
