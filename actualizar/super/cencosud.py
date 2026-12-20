"""Precios de Jumbo y Santa Isabel (Cencosud) → docs/super/jumbo.json y docs/super/santaisabel.json

Uso:
    python cencosud.py jumbo
    python cencosud.py santaisabel
    python cencosud.py            # las dos

Fuente: el mismo servicio que usa el sitio (POST https://bff.<sitio>/catalog/plp, header apiKey público
que viene en el JS del sitio; si deja de funcionar, buscar `catalogApiKey:"` en
https://assets.<sitio>/_next/static/chunks/*.js). Se recorre por categoría (200 productos por llamada).
El EAN sale del catálogo público de VTEX (hasta 50 SKUs por llamada).
Precios nacionales: la tienda (`store`) solo afecta el surtido, se usa la del sitio por defecto.
"""
import re
import sys
import time

import comun

SITIOS = {
    "jumbo": {
        "nombre": "Jumbo",
        "bff": "https://bff.jumbo.cl/catalog/plp",
        "apikey": "be-reg-groceries-jumbo-catalog-w54byfvkmju5",
        "store": "jumboclj512",
        "vtex": "https://jumbocl.vtexcommercestable.com.br",
        "categorias": {  # categorías de primer nivel de supermercado (menú del sitio): ruta → nombre
            "despensa": "Despensa", "lacteos-huevos-y-congelados": "Lácteos, Huevos y Congelados",
            "quesos-y-fiambres": "Quesos y Fiambres", "carnes-y-pescados": "Carnes y Pescados",
            "frutas-y-verduras": "Frutas y Verduras", "panaderia-y-pasteleria": "Panadería y Pastelería",
            "chocolates-galletas-y-snacks": "Chocolates, Galletas y Snacks",
            "licores-bebidas-y-aguas": "Licores, Bebidas y Aguas", "limpieza": "Limpieza",
            "belleza-y-cuidado-personal": "Belleza y Cuidado Personal", "bebe-y-jugueteria": "Bebé y Juguetería",
            "mascotas": "Mascotas"},
        "minimo": 8000,
    },
    "santaisabel": {
        "nombre": "Santa Isabel",
        "bff": "https://bff.santaisabel.cl/catalog/plp",
        "apikey": "be-reg-groceries-sisa-catalog-wdhhq5a2fken",
        "store": "pedrofontova",   # obligatorio en Santa Isabel (sin store devuelve 0)
        "vtex": "https://santaisabel.vtexcommercestable.com.br",
        "categorias": {
            "despensa": "Despensa", "lacteos-huevos-y-congelados": "Lácteos, Huevos y Congelados",
            "quesos-y-fiambres": "Quesos y Fiambres", "carnes-y-pescados": "Carnes y Pescados",
            "frutas-y-verduras": "Frutas y Verduras", "panaderia-y-pasteleria": "Panadería y Pastelería",
            "chocolates-galletas-y-snacks": "Chocolates, Galletas y Snacks", "botilleria": "Botillería",
            "comidas-preparadas": "Comidas Preparadas", "limpieza": "Limpieza",
            "cuidado-personal-y-bebe": "Cuidado Personal y Bebé", "mascotas": "Mascotas"},
        "minimo": 3000,
    },
}
# subcategorías que no son de supermercado (si aparecen dentro de una categoría incluida)
EXCLUIR = re.compile(r"juguet|librer|escolar|electro|tecnolog|vestuario|ferreter|deporte|jard[ií]n|automo", re.I)
POR_PAGINA = 200


def texto_promo(promos):
    """Promos por cantidad (2 x $2.790, 3x2) y con tarjeta Cencosud. Devuelve (texto, precio_tarjeta)."""
    textos, tarjeta = [], 0
    for pr in promos or []:
        if pr.get("userProperties") not in (None, "ALL"):   # p. ej. solo clientes Prime
            continue
        con_tarjeta = pr.get("paymentMethods") not in (None, "ALL")
        m, n, tipo = pr.get("mQuantity") or 1, pr.get("nQuantity") or 0, pr.get("type")
        t = ""
        if tipo == "mx" and m > 1 and pr.get("value"):
            t = f"{m} x ${comun.miles(pr['value'])}"
        elif tipo == "mxn" and m > 1 and n:
            t = f"{m}x{n}"
        elif con_tarjeta and m == 1 and pr.get("unitPrice"):
            tarjeta = int(pr["unitPrice"]) if not tarjeta else min(tarjeta, int(pr["unitPrice"]))
        if t:
            textos.append(t + (" con Tarjeta Cencosud" if con_tarjeta else ""))
    return " · ".join(dict.fromkeys(textos)), tarjeta


def imagen(url):
    # https://jumbocl.vteximg.com.br/arquivos/ids/298693-250-250/Arroz....jpg?v=... → .../ids/298693-250-250
    m = re.match(r"(https?://[^/]+/arquivos/ids/\d+)(?:-\d+-\d+)?", url or "")
    return m.group(1) + "-250-250" if m else (url or "").split("?")[0]


def fila(p, ruta):
    it = p["items"][0]
    precio = comun.clp(it.get("price"))
    normal = comun.clp(it.get("listPrice"))
    promo, tarjeta = texto_promo(it.get("promotions"))
    ppum = ""
    if it.get("ppumPrice") and it.get("ppumMeasurementUnit"):
        ppum = f"${comun.miles(it['ppumPrice'])} x {it['ppumMeasurementUnit']}"
    return [str(it["skuId"]), (it.get("name") or "").strip(), (p.get("brand") or "").strip(), precio,
            normal if normal > precio else 0, tarjeta if 0 < tarjeta < precio else 0, ppum,
            ruta, "", imagen((it.get("images") or [""])[0]), promo]


def subcategorias(d):
    """Subcategorías del nivel siguiente (el BFF las entrega en las facetas categoryN)."""
    return next((f["values"] for f in d.get("facets") or [] if f.get("key") == "category2"), [])


def correr(tienda):
    cfg = SITIOS[tienda]
    t0 = time.time()
    c = comun.Cliente({"apiKey": cfg["apikey"], "Content-Type": "application/json", "Accept": "application/json"})

    def plp(ruta, desde, hasta):
        nivel = len([x for x in ruta.split("/") if x])
        body = {"selectedFacets": [{"key": f"category{nivel}", "value": ruta}],
                "store": cfg["store"], "from": desde, "to": hasta}
        return c.pedir("POST", cfg["bff"], json=body)

    productos, avisos = {}, []   # sku → (producto, "Categoría > Subcategoría > Tipo")

    def recorrer(ruta, n1, arbol, primera=None):
        """Pagina una categoría (nivel 1 o 2). La ruta de cada producto se arma con n1 y los nombres de
        subcategoría que aparecen en su categoryNames (arbol: {nivel 2: {nivel 3, ...}})."""
        d = primera or plp(ruta, 0, POR_PAGINA)
        total = d.get("results") or 0
        vistos = 0
        while True:
            for p in d.get("products") or []:
                if not p.get("items"):
                    continue
                vistos += 1
                sku = str(p["items"][0]["skuId"])
                if sku not in productos:
                    nombres = p.get("categoryNames") or []
                    n2 = next((n for n in nombres if n in arbol), "")
                    n3 = next((n for n in nombres if n in arbol.get(n2, ())), "")
                    productos[sku] = (p, " > ".join(x for x in (n1, n2, n3) if x))
            if vistos >= total or not d.get("products"):
                break
            d = plp(ruta, vistos, min(vistos + POR_PAGINA, total))
        if vistos < total - 5:
            avisos.append(f"{ruta}: {vistos}/{total}")

    for cat, n1 in cfg["categorias"].items():
        ruta = "/" + cat
        d = plp(ruta, 0, POR_PAGINA)
        if not d.get("results"):
            avisos.append(f"{ruta}: 0 productos (¿cambió la categoría?)")
            continue
        subs = subcategorias(d)
        malas = [s for s in subs if EXCLUIR.search(s["displayName"])]
        if malas:
            print(f"  {ruta}: sin {', '.join(s['displayName'] for s in malas)}", flush=True)
        arbol = {}   # subcategoría → sus tipos (nivel 3)
        for s in subs:
            if s in malas:
                continue
            d2 = plp(s["value"], 0, POR_PAGINA)
            arbol[s["displayName"]] = {x["displayName"] for x in subcategorias(d2)}
            recorrer(s["value"], n1, {s["displayName"]: arbol[s["displayName"]]}, d2)
        # segunda pasada por la categoría completa: la paginación del sitio no es estable y en cada
        # subcategoría se pierden algunos productos (además de los que no están en ninguna subcategoría)
        if not malas:
            recorrer(ruta, n1, arbol, d)
        print(f"  {ruta}: {len(productos)} acumulados", flush=True)

    filas = [fila(p, ruta) for p, ruta in productos.values()]

    # EAN desde el catálogo VTEX (50 SKUs por llamada)
    eans, skus = {}, [f[0] for f in filas]
    for i in range(0, len(skus), 50):
        lote = skus[i:i + 50]
        try:
            res = c.pedir("GET", cfg["vtex"] + "/api/catalog_system/pub/products/search",
                          params=[("fq", f"skuId:{s}") for s in lote] + [("_from", 0), ("_to", 49)],
                          headers={"Content-Type": None, "apiKey": None})
        except Exception as e:   # sin EAN se puede comparar igual por nombre
            avisos.append(f"EAN lote {i // 50}: {str(e)[:100]}")
            continue
        for p in res:
            for it in p.get("items") or []:
                if it.get("ean"):
                    eans[str(it["itemId"])] = str(it["ean"]).strip()
    for f in filas:
        f[8] = eans.get(f[0], "")

    destino = comun.guardar(tienda, cfg["nombre"], filas, cfg["minimo"])
    comun.resumen(tienda, filas, destino, t0, c.llamadas)
    for a in avisos:
        print("  aviso:", a)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    pedidas = [a for a in sys.argv[1:] if a in SITIOS] or list(SITIOS)
    errores = 0
    for t in pedidas:
        try:
            correr(t)
        except Exception as e:
            errores += 1
            print(f"{t}: FALLÓ ({type(e).__name__}: {e}); se conserva el archivo anterior", file=sys.stderr)
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
