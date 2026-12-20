"""Utilidades compartidas por los lectores de precios de supermercados.

- Sesión requests con User-Agent de navegador, pausa mínima entre llamadas (~2,5 por segundo)
  y reintentos con espera creciente.
- guardar(): escribe docs/super/<tienda>.json compacto, solo si el resultado es razonable
  (si algo falla, el archivo anterior queda intacto).
"""
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
DESTINO = Path(__file__).resolve().parents[2] / "docs" / "super"
PAUSA = 0.4          # segundos mínimos entre llamadas (≈ 2,5 por segundo)
REINTENTOS = 5


class Cliente:
    def __init__(self, headers=None):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "es-CL,es;q=0.9"})
        if headers:
            self.s.headers.update(headers)
        self._ultimo = 0.0
        self.llamadas = 0

    def _esperar(self):
        falta = PAUSA - (time.monotonic() - self._ultimo)
        if falta > 0:
            time.sleep(falta)
        self._ultimo = time.monotonic()

    def pedir(self, metodo, url, **kw):
        """Devuelve el JSON. Reintenta en errores de red, 429 y 5xx; otros errores se lanzan."""
        kw.setdefault("timeout", 40)
        ultimo_error = None
        for intento in range(REINTENTOS):
            self._esperar()
            self.llamadas += 1
            try:
                r = self.s.request(metodo, url, **kw)
                if r.status_code == 429 or r.status_code >= 500:
                    ultimo_error = f"HTTP {r.status_code}: {r.text[:150]}"
                elif r.status_code >= 400:
                    raise RuntimeError(f"{url} respondió HTTP {r.status_code}: {r.text[:200]}")
                else:
                    return r.json()
            except (requests.ConnectionError, requests.Timeout, ValueError) as e:
                ultimo_error = f"{type(e).__name__}: {e}"
            espera = 2 ** (intento + 1)
            print(f"   reintento {intento + 1} en {espera}s ({url.split('/')[2]}: {ultimo_error[:100]})", file=sys.stderr, flush=True)
            time.sleep(espera)
        raise RuntimeError(f"{url} falló {REINTENTOS} veces. Último error: {ultimo_error}")


def clp(x):
    """'$1.050' / '1.050' / 1050 -> 1050 (int) o 0."""
    if x is None:
        return 0
    if isinstance(x, (int, float)):
        return int(round(x))
    m = re.search(r"\d[\d.]*", str(x))
    return int(m.group(0).replace(".", "")) if m else 0


def miles(n):
    return f"{int(n):,}".replace(",", ".")


def ahora():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Santiago")).isoformat(timespec="seconds")
    except Exception:
        return datetime.now().astimezone().isoformat(timespec="seconds")


def prefijo_comun(urls):
    """Prefijo común de las URLs, cortado en el último '/'."""
    urls = [u for u in urls if u]
    if not urls:
        return ""
    p = os.path.commonprefix(urls)
    return p[: p.rfind("/") + 1] if "/" in p else ""


def guardar(tienda, nombre, filas, minimo=1000):
    """filas: [id, nombre, marca, precio, normal, tarjeta, ppum, cat, ean, img, promo].
    No escribe si hay pocos productos (menos de `minimo` o menos de la mitad que la vez anterior)."""
    destino = DESTINO / f"{tienda}.json"
    anterior = 0
    if destino.exists():
        try:
            anterior = len(json.loads(destino.read_text(encoding="utf-8")).get("productos", []))
        except Exception:
            pass
    if len(filas) < minimo or len(filas) < anterior * 0.5:
        raise RuntimeError(f"solo {len(filas)} productos (antes {anterior}); se conserva el archivo anterior")
    pref = prefijo_comun([f[9] for f in filas])
    for f in filas:
        if f[9]:
            f[9] = f[9][len(pref):]
    salida = {"tienda": tienda, "nombre": nombre, "actualizado": ahora(), "img": pref, "productos": filas}
    DESTINO.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, destino)
    return destino


def resumen(tienda, filas, destino, t0, llamadas):
    con_ean = sum(1 for f in filas if f[8])
    ofertas = sum(1 for f in filas if f[4] or f[5] or f[10])
    print(f"{tienda}: {len(filas)} productos | {con_ean} con EAN | {ofertas} con oferta | "
          f"{destino.stat().st_size // 1024} KB | {llamadas} llamadas | {time.time() - t0:.0f}s")
