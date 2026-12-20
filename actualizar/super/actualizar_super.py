"""Actualiza los precios de supermercados (docs/super/<tienda>.json).

Uso (desde cualquier carpeta):
    python actualizar_super.py                 # todas
    python actualizar_super.py jumbo tottus    # solo algunas

Cada tienda corre en su propio proceso (en paralelo): si una falla se conserva su archivo anterior y se sigue con las otras.
"""
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = Path(__file__).resolve().parent
DESTINO = BASE.parents[1] / "docs" / "super"
TIENDAS = {  # tienda: (script, argumentos)
    "jumbo": ("cencosud.py", ["jumbo"]),
    "santaisabel": ("cencosud.py", ["santaisabel"]),
    "tottus": ("tottus.py", []),
}


def correr(t):
    """Corre una tienda en un proceso aparte. Devuelve (salida, error o None, segundos)."""
    script, args = TIENDAS[t]
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, str(BASE / script), *args], cwd=BASE, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=1800)
        salida = (r.stdout + r.stderr).strip()
        error = None if r.returncode == 0 else (salida.splitlines() or ["sin mensaje"])[-1][:200]
    except subprocess.TimeoutExpired:
        salida, error = "", "tardó más de 30 minutos"
    return salida, error, time.time() - t0


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pedidas = [a for a in sys.argv[1:] if a in TIENDAS] or list(TIENDAS)
    # las tiendas están en sitios distintos: se leen en paralelo (cada una respeta su propia pausa)
    print(f"Leyendo {', '.join(pedidas)} ...", flush=True)
    errores = {}
    with ThreadPoolExecutor(len(pedidas)) as ex:
        resultados = dict(zip(pedidas, ex.map(correr, pedidas)))
    for t, (salida, error, seg) in resultados.items():
        print(f"→ {t}  {'OK' if not error else 'FALLÓ'} ({seg:.0f}s)")
        print("\n".join("   " + l for l in salida.splitlines()[-15:]))
        if error:
            errores[t] = error

    print("\nPrecios de supermercados:")
    for t in TIENDAS:
        p = DESTINO / f"{t}.json"
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            info = f"{len(d['productos']):>6} productos  {p.stat().st_size // 1024:>5} KB  ({d.get('actualizado', '')})"
        else:
            info = "sin datos"
        print(f"  {t:<12} {info}{'  ⚠ ' + errores[t] if t in errores else ''}")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
