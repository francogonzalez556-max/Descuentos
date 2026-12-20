"""Precios de Tottus → docs/super/tottus.json

Uso:
    python tottus.py

Fuente: la API JSON del sitio (plataforma Falabella):
    GET https://www.tottus.cl/s/browse/v1/listing/cl?categoryId=CATG...&page=N   (48 por página)
Se recorre el árbol de categorías (el filtro "Categoría" de cada listado trae las subcategorías)
hasta las hojas, y cada hoja se pagina completa. El EAN no viene en el listado (no se pide la ficha).
Precio nacional (la zona no cambia el precio).
"""
import re
import sys
import time

import comun

API = "https://www.tottus.cl/s/browse/v1/listing/cl"
# categorías de primer nivel de supermercado (las demás: hogar, electro, aire libre, etc. no se leen)
CATEGORIAS = {
    "CATG27055": "Despensa", "CATG27084": "Cuidado Personal", "CATG27072": "Desayuno y Dulces",
    "CATG29182": "Bebestibles", "CATG27074": "Aseo y Limpieza", "CATG27139": "Lácteos y Quesos",
    "CATG27073": "Congelados", "CATG27075": "Panadería y Pastelería", "CATG27109": "Fiambres y Huevos",
    "CATG27087": "Mundo Bebé", "CATG27078": "Mascotas", "CATG27070": "Frutas y Verduras",
    "CATG27069": "Carnes", "CATG27178": "Platos Preparados",
}
EXCLUIR = re.compile(r"juguet|librer|escolar|electro|tecnolog|vestuario|ferreter|deporte|"
                     r"jard[ií]n|automo", re.I)
MINIMO = 6000


def precios(p):
    pr = {x.get("type"): x for x in p.get("prices") or []}
    actual = pr.get("internetPrice") or pr.get("eventPrice") or pr.get("normalPrice") or {}
    precio = comun.clp((actual.get("price") or [None])[0])
    normal = pr.get("normalPrice") if pr.get("normalPrice") is not actual else None
    normal = comun.clp((normal.get("price") or [None])[0]) if normal and normal.get("crossed") else 0
    tarjeta = comun.clp(((pr.get("cmrPrice") or {}).get("price") or [None])[0])
    pum = actual.get("pum") or {}
    ppum = ""
    if pum.get("price") and pum.get("label"):
        ppum = f"${comun.miles(comun.clp(pum['price'][0]))} x {pum['label'].lower()}"
    return precio, normal if normal > precio else 0, tarjeta if 0 < tarjeta < precio else 0, ppum


def nombre(p):
    """Agrega el formato ("1 LT") si el nombre no trae ya esa cantidad."""
    n = (p.get("displayName") or "").strip()
    fmt = ((p.get("measurements") or {}).get("format") or "").strip()
    nums = re.findall(r"\d+(?:[.,]\d+)?", fmt.replace(",", "."))
    if fmt and not (nums and re.search(rf"(?<![\d.]){re.escape(nums[-1])}(?![\d.]*\d)", n.replace(",", "."))):
        n = f"{n} {fmt.lower()}"
    return n


def promo(p):
    t = []
    for b in p.get("multipurposeBadges") or []:
        if b.get("id") == "sticker-mxn" and b.get("label"):
            # "Agrega 3 X $999" → "3 x $999"
            m = re.search(r"(\d+)\s*[xX]\s*\$\s*([\d.]+)", b["label"])
            if m:
                t.append(f"{m.group(1)} x ${comun.miles(comun.clp(m.group(2)))}")
            else:   # "Agrega 3 X 2" → "3x2"
                t.append(re.sub(r"\s*[xX]\s*", "x", re.sub(r"^agrega\s+", "", b["label"], flags=re.I)).strip())
    for x in p.get("promotions") or []:
        if isinstance(x, dict) and (x.get("label") or x.get("text")):
            t.append(str(x.get("label") or x.get("text"))[:30])
    return " · ".join(dict.fromkeys(t))


def imagen(p):
    """https://media.tottus.cl/tottusCL/04006244_1/public (1500 px) → https://media.tottus.cl/tottusCL/04006244_1/w=240
    (las pocas con otra forma se convierten a esa o se dejan sin imagen, para que todas compartan el prefijo)."""
    u = ((p.get("mediaUrls") or [""])[0] or "").split("?")[0]
    m = re.search(r"/tottusCL/([^/]+)(?:/[^/]*)?$", u)
    return f"https://media.tottus.cl/tottusCL/{m.group(1)}/w=240" if m else ""


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    t0 = time.time()
    c = comun.Cliente({"Accept": "application/json, text/plain, */*"})
    productos, avisos = {}, []

    def pagina(cid, n):
        d = c.pedir("GET", API, params={"categoryId": cid, "page": n})
        if "data" not in d:
            raise RuntimeError(f"categoría {cid} no existe (respuesta {str(d)[:80]})")
        return d["data"]

    def guardar_pagina(d, ruta):
        n = 0
        for p in d.get("results") or []:
            pid = str(p.get("productId") or "")
            if not pid:
                continue
            n += 1
            ya = productos.get(pid)
            # los patrocinados aparecen fuera de su categoría: su ruta solo vale si no hay otra
            if ya is None or (ya[1] and not p.get("isSponsored")):
                productos[pid] = (p, bool(p.get("isSponsored")), ruta)
        return n

    def recorrer(cid, profundidad=0):
        d = pagina(cid, 1)
        ruta = " > ".join(b["label"] for b in reversed(d.get("breadcrumb") or []) if b.get("label"))
        total = (d.get("pagination") or {}).get("count") or 0
        hijos = next((f["values"] for f in d.get("facets") or [] if f.get("name") == "Categoría"), [])
        hijos = [h for h in hijos if h.get("id") and h["id"] != cid]
        if hijos and profundidad < 4:
            buenos = [h for h in hijos if not EXCLUIR.search(h.get("title") or "")]
            malos = [h["title"] for h in hijos if h not in buenos]
            if malos:
                print(f"    {ruta}: sin {', '.join(malos)}", flush=True)
            for h in buenos:
                recorrer(h["id"], profundidad + 1)
            # si las subcategorías no cubren todo el padre, leer también el padre
            if not malos and sum(h.get("count") or 0 for h in buenos) < total - 5:
                hijos = []
            else:
                return
        paginas = -(-total // 48)
        leidos = guardar_pagina(d, ruta)
        for n in range(2, paginas + 1):
            leidos += guardar_pagina(pagina(cid, n), ruta)
        if leidos < total - 5:
            avisos.append(f"{ruta}: {leidos}/{total}")

    for cid, nom in CATEGORIAS.items():
        try:
            recorrer(cid)
        except RuntimeError as e:
            if "no existe" in str(e):
                avisos.append(f"{nom}: {e}")
                continue
            raise
        print(f"  {nom}: {len(productos)} acumulados", flush=True)

    vendedores = {}
    filas = []
    for p, _, ruta in productos.values():
        vendedores[p.get("sellerId")] = vendedores.get(p.get("sellerId"), 0) + 1
        precio, normal, tarjeta, ppum = precios(p)
        if not precio:
            continue
        filas.append([str(p["productId"]), nombre(p), (p.get("brand") or "").strip(), precio, normal, tarjeta,
                      ppum, ruta, "", imagen(p), promo(p)])
    destino = comun.guardar("tottus", "Tottus", filas, MINIMO)
    comun.resumen("tottus", filas, destino, t0, c.llamadas)
    if set(vendedores) - {"TOTTUS_CHILE"}:
        print("  vendedores:", vendedores)
    for a in avisos:
        print("  aviso:", a)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"tottus: FALLÓ ({type(e).__name__}: {e}); se conserva el archivo anterior", file=sys.stderr)
        sys.exit(1)
