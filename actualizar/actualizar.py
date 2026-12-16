"""Actualiza los descuentos de todas las fuentes y genera docs/data.json.

Uso (desde cualquier carpeta):
    python actualizar.py              # todas las fuentes
    python actualizar.py entel wom    # solo algunas

Si una fuente falla se conserva su último JSON bueno y se marca con error.
"""
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
FUENTES = ["bancochile", "scotiabank", "falabella", "entel", "vtr", "wom"]
NOMBRES = {"bancochile": "Banco de Chile", "scotiabank": "Scotiabank", "falabella": "Falabella CMR",
           "entel": "Entel", "vtr": "VTR", "wom": "WOM"}
CATEGORIAS = {"comida", "vestuario", "entretencion", "viajes", "belleza_salud", "hogar", "supermercado",
              "tecnologia", "auto", "educacion", "mascotas", "servicios", "otros"}
CAMPOS = ["id", "comercio", "titulo", "pct", "detalle", "categoria", "subcategoria", "dias", "modalidad",
          "medio", "tope", "desde", "hasta", "url", "imagen", "regiones", "locales"]


def correr(fuente):
    script = BASE / "fuentes" / f"{fuente}.py"
    if not script.exists():
        return False, "sin script"
    t = time.time()
    r = subprocess.run([sys.executable, str(script)], cwd=BASE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    ok = r.returncode == 0
    msg = f"{time.time() - t:.0f}s"
    if not ok:
        msg += " | " + (r.stderr or r.stdout).strip().splitlines()[-1][:200] if (r.stderr or r.stdout).strip() else ""
    return ok, msg


def limpiar(it, fuente, hoy):
    x = {k: it.get(k) for k in CAMPOS}
    x["f"] = fuente
    x["id"] = str(x["id"] or "")
    x["comercio"] = (x["comercio"] or "").strip() or "(sin nombre)"
    x["titulo"] = (x["titulo"] or "").strip()
    if x["categoria"] not in CATEGORIAS:
        x["categoria"] = "otros"
    x["dias"] = sorted({int(d) for d in (x["dias"] or []) if str(d).isdigit() and 1 <= int(d) <= 7})
    x["modalidad"] = [m for m in (x["modalidad"] or []) if m in ("presencial", "online")]
    if isinstance(x["pct"], str):
        try:
            x["pct"] = float(x["pct"].replace(",", "."))
        except ValueError:
            x["pct"] = None
    if x["pct"] is not None and not (0 < x["pct"] <= 100):
        x["pct"] = None
    # ¿es realmente un descuento? (canjes, cuotas sin interés, tasas de crédito → "otro")
    texto = f"{x['comercio']} {x['titulo']}".lower()
    es_dcto = re.search(r"dcto|dto\b|descuento|\d\s*x\s*\d|gratis|\$\s?\d", texto)
    if not es_dcto and re.search(r"canje|cuotas?|tasa|inter[eé]s|d[oó]lares[- ]premio|millas|puntos|scotiapesos", texto):
        x["pct"] = None
        x["tipo"] = "otro"
    if isinstance(x["pct"], float) and x["pct"].is_integer():
        x["pct"] = int(x["pct"])
    if x["detalle"] and len(x["detalle"]) > 800:
        x["detalle"] = x["detalle"][:800].rsplit(" ", 1)[0] + "…"
    # quitar vacíos para achicar el archivo
    return {k: v for k, v in x.items() if v not in (None, "", [])} | {"f": fuente, "id": x["id"]}


LOCALES = {"bancochile"}  # fuentes cuyas imágenes no se pueden mostrar desde otro sitio (bloqueo anti-robots)


def logos_locales(items):
    """Descarga, achica y guarda en docs/logos/ los logos de LOCALES; cambia 'imagen' a la copia local.
    Lo ya descargado se reutiliza; si una descarga falla se deja la URL original (la app muestra la inicial)."""
    import hashlib
    import io
    from concurrent.futures import ThreadPoolExecutor
    try:
        import requests
        from PIL import Image
    except ImportError:
        print("  (sin Pillow: no se copian logos)")
        return
    carpeta = BASE.parent / "docs" / "logos"
    carpeta.mkdir(exist_ok=True)
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"

    def nombre(url):
        return hashlib.sha1(url.encode()).hexdigest()[:16] + ".webp"

    def bajar(url):
        p = carpeta / nombre(url)
        if p.exists():
            return True
        try:
            r = s.get(url, timeout=25)
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content))
            im = im.convert("RGBA") if im.mode in ("P", "LA", "RGBA") else im.convert("RGB")
            im.thumbnail((200, 200))
            im.save(p, "WEBP", quality=82)
            return True
        except Exception:
            return False

    urls = sorted({i["imagen"] for i in items if i["f"] in LOCALES and str(i.get("imagen", "")).startswith("http")})
    with ThreadPoolExecutor(8) as ex:
        ok = dict(zip(urls, ex.map(bajar, urls)))
    for i in items:
        u = i.get("imagen")
        if u in ok and ok[u]:
            i["imagen"] = "logos/" + nombre(u)
    usados = {nombre(u) for u, v in ok.items() if v}
    for p in carpeta.glob("*.webp"):  # borrar logos de beneficios que ya no existen
        if p.name not in usados:
            p.unlink()
    print(f"  logos locales: {sum(ok.values())}/{len(urls)}")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pedidas = [a for a in sys.argv[1:] if a in FUENTES] or FUENTES
    hoy = datetime.now().strftime("%Y-%m-%d")
    (BASE / "datos").mkdir(exist_ok=True)
    errores = {}
    for f in pedidas:
        print(f"→ {NOMBRES[f]:<15}", end=" ", flush=True)
        try:
            ok, msg = correr(f)
        except subprocess.TimeoutExpired:
            ok, msg = False, "tardó demasiado"
        print("OK" if ok else "FALLÓ", msg)
        if not ok:
            errores[f] = msg

    fuentes, items = [], []
    for f in FUENTES:
        p = BASE / "datos" / f"{f}.json"
        if not p.exists():
            fuentes.append({"fuente": f, "nombre": NOMBRES[f], "total": 0, "error": errores.get(f, "sin datos")})
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        vistos, propios = set(), []
        for it in d.get("items", []):
            x = limpiar(it, f, hoy)
            if f == "entel" and x.get("hasta") and x["hasta"] < hoy and x.get("subcategoria") != "Eventos":
                # Entel sigue publicando beneficios con el texto legal desactualizado: si está en el sitio, vale
                x.pop("hasta")
            if x.get("hasta") and x["hasta"] < hoy:
                continue  # ya vencido
            if x["id"] in vistos:
                continue
            vistos.add(x["id"])
            propios.append(x)
        items += propios
        fuentes.append({"fuente": f, "nombre": d.get("nombre") or NOMBRES[f], "actualizado": d.get("actualizado"),
                        "total": len(propios), **({"error": errores[f]} if f in errores else {})})

    logos_locales(items)
    try:
        import geo
        print("  " + geo.ubicar(items))
    except Exception as e:  # el mapa nunca debe impedir publicar los descuentos
        print(f"  (no se pudieron ubicar locales: {e})")
    salida = {"generado": datetime.now().isoformat(timespec="seconds"), "fuentes": fuentes, "items": items}
    destino = BASE.parent / "docs" / "data.json"
    destino.write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"\n{len(items)} descuentos vigentes → {destino} ({destino.stat().st_size // 1024} KB)")
    for f in fuentes:
        print(f"  {f['nombre']:<15} {f['total']:>5}{'  ⚠ ' + f['error'] if f.get('error') else ''}")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
