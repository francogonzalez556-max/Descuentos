"""Fuente: WOM — "Club WOM / Beneficios" (https://www.wom.cl/beneficios/).

La página pública /beneficios lista (HTML estático) solo los beneficios destacados
de la web, cada uno con su ficha /beneficios/marcas/<slug>/ (título, días, vigencia
y condiciones). El catálogo completo (cientos de cupones, operado por Bonda) está
solo dentro de la App WOM / MiWOM y requiere iniciar sesión, así que aquí se
extrae únicamente lo que WOM publica abiertamente. No hay endpoint JSON público.

Uso: python fuentes/wom.py  (desde la carpeta actualizar/)
"""
# ---------------------------------------------------------------------------
# Utilidades comunes (copiadas en cada fuente para que el script sea autónomo)
# ---------------------------------------------------------------------------
import json
import os
import re
import sys
import unicodedata
from datetime import date, datetime
from html import unescape

import requests

UA = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept-Language": "es-CL,es;q=0.9",
}
TIMEOUT = 30
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DIAS = {"lunes": 1, "martes": 2, "miercoles": 3, "jueves": 4, "viernes": 5,
        "sabado": 6, "domingo": 7}
_DIA_RE = r"(lunes|martes|miercoles|jueves|viernes|sabado|domingo)s?"
MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
         "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
         "noviembre": 11, "diciembre": 12}

CATEGORIAS = {"comida", "vestuario", "entretencion", "viajes", "belleza_salud", "hogar",
              "supermercado", "tecnologia", "auto", "educacion", "mascotas", "servicios",
              "otros"}

# Palabras clave para afinar categorías genéricas ("Tiendas", "Convenio", ...)
KW_CATEGORIA = [
    ("mascotas", ["mascota", "perros y gatos", "super zoo", "superzoo", "dogin", "doggo", "petshop", "pet "]),
    ("auto", ["carvuk", "bencina", "combustible", "neumat", "lubricent", "automotri",
              "estacionamiento", "parking", "lavado de auto", "para tu auto", "autopista"]),
    ("belleza_salud", ["farmacia", "clinica", "optica", "anteojo", "dental", "odontolog",
                       "salud", "belleza", "spa", "cosmet", "skin", "body shop", "perfum",
                       "natura", "gimnasio", "gym", "examen", "lentes"]),
    ("educacion", ["diplomado", "curso", "eclass", "educaci", "libreria", "idioma",
                   "universidad", "colegio", "libro", "berlitz", "english", "clases de ingles"]),
    ("viajes", ["viaje", "hotel", "turbus", "condor bus", "flixbus", "pasaje", "vuelo",
                "assist card", "tur.com", "turismo", "aerolinea", "glamping", "termas",
                "estadia", "alojamiento"]),
    ("vestuario", ["adidas", "nike", "zapat", "ropa", "vestuario", "calzado", "belsport",
                   "marathon", "penguin", "moda", "jeans", "caffarena", "revesderecho",
                   "mota", "caramel", "head ", "bags"]),
    ("tecnologia", ["tecnolog", "celular", "smartphone", "electro", "computa", "notebook",
                    " lg", "samsung", "gamer", "audifono"]),
    ("hogar", ["hogar", "lipigas", "abastible", "gas licuado", "mueble", "decoraci",
               "botellon", "cilindro", "electrodomest", "aspiradora", "thomas", "siegen"]),
    ("supermercado", ["supermercado", "jumbo", "lider", "unimarc", "tottus", "santa isabel"]),
    ("comida", ["restauran", "cafe", "coffee", "pizza", "burger", "comida", "sushi",
                "helado", "cafeteria", "coca-cola", "cerveza", "vino", "vina ", "rappi",
                "pedidosya", "delivery de comida", "foods", "la barra"]),
    ("entretencion", ["cine", "concierto", "entrada", "parque", "zoo", "acuario", "juego",
                      "streaming", "musica", "teatro", "evento", "show", "kidzania"]),
]


def sin_acentos(s):
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def limpiar(s, maximo=None):
    """HTML -> texto plano compacto."""
    s = s or ""
    s = re.sub(r"<\s*(br|/p|/li|/div|/h\d)\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = unescape(s).replace("\xa0", " ").replace("\u2028", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s).strip()
    if maximo and len(s) > maximo:
        s = s[:maximo - 1].rstrip() + "…"
    return s


def refinar_categoria(cat, *textos):
    if cat not in CATEGORIAS:
        cat = "otros"
    if cat != "otros":
        return cat
    t = " " + sin_acentos(" ".join(x or "" for x in textos)) + " "
    for nueva, kws in KW_CATEGORIA:
        if any(k in t for k in kws):
            return nueva
    return "otros"


def extraer_pct(*textos):
    for t in textos:
        if not t:
            continue
        m = re.search(r"(\d{1,3}(?:[.,]\d+)?)\s*%", t)
        if m:
            v = float(m.group(1).replace(",", "."))
            if 0 < v <= 100:
                return int(v) if v.is_integer() else v
    return None


def extraer_dias(texto):
    """Devuelve lista de días (1..7). [] = todos los días / no especificado."""
    t = sin_acentos(texto)
    if not t:
        return []
    dias = set()
    excluidos = set()
    for m in re.finditer(r"(excepto|salvo|menos|no (?:es )?valido|no aplica)\s+(?:los?\s+|el\s+|dias?\s+)*"
                         + _DIA_RE + r"(?:\s*(?:,|y|e|o)\s*" + _DIA_RE + r")*", t):
        for d in re.findall(_DIA_RE, m.group(0)):
            excluidos.add(DIAS[d])
        t = t.replace(m.group(0), " ")
    for m in re.finditer(r"(?:de|desde)?\s*" + _DIA_RE + r"\s+(?:a|hasta)\s+(?:los?\s+|el\s+)?" + _DIA_RE, t):
        a, b = DIAS[m.group(1)], DIAS[m.group(2)]
        rango = list(range(a, b + 1)) if a <= b else list(range(a, 8)) + list(range(1, b + 1))
        dias.update(rango)
        t = t.replace(m.group(0), " ")
    if re.search(r"fin(es)? de semana", t):
        dias.update([6, 7])
    for d in re.findall(r"\b" + _DIA_RE + r"\b", t):
        dias.add(DIAS[d])
    if not dias and excluidos:
        dias = set(range(1, 8)) - excluidos
    else:
        dias -= excluidos
    if len(dias) == 7:
        return []
    return sorted(dias)


def extraer_modalidad(texto):
    t = sin_acentos(texto)
    # quitar menciones al canal de canje del propio programa (no es el canal de compra)
    t = re.sub(r"app (entel|wom|claro|mi ?claro|miwom)|mi ?wom|mis cupones|obtener cupon|"
               r"desde la app|en la app\b(?! del comercio)", " ", t)
    mod = []
    if re.search(r"\bonline\b|on-line|en linea|\bweb\b|sitio|www\.|\.cl\b|\.com\b|"
                 r"\bapp\b|aplicacion|e-?commerce|tienda virtual|ecommerce|call center|"
                 r"delivery|despacho", t):
        mod.append("online")
    if re.search(r"presencial|\blocal(es)?\b|tiendas? fisicas?|\bsucursal|restaurant|"
                 r"\bsalas?\b|\bsalones\b|en tienda(?!s? online| virtual| web)|"
                 r"\btiendas\b(?! online| virtual| web)|en caja|punto de venta|boleteria|"
                 r"cafeterias|en el local|mostrar tu codigo|presenta(r)? (el|tu) codigo", t):
        mod.append("presencial")
    return mod


def _fecha(d, m, a):
    try:
        a = int(a)
        if a < 100:
            a += 2000
        return date(a, int(m), int(d)).isoformat()
    except (ValueError, TypeError):
        return None


_F_NUM = r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})"
_F_TXT = r"(\d{1,2})\s+de\s+(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)(?:\s+(?:de|del)?\s*(\d{4}))?"


def _todas_fechas(t):
    """[(pos, iso)] de todas las fechas del texto (sin acentos)."""
    out = []
    for m in re.finditer(_F_NUM, t):
        f = _fecha(m.group(1), m.group(2), m.group(3))
        if f:
            out.append((m.start(), m.end(), f))
    for m in re.finditer(_F_TXT, t):
        anio = m.group(3)
        if not anio:
            # año implícito: el de la siguiente fecha con año, o el actual
            m2 = re.search(r"\b(20\d{2})\b", t[m.end():m.end() + 60])
            anio = m2.group(1) if m2 else str(date.today().year)
        f = _fecha(m.group(1), MESES[m.group(2)], anio)
        if f:
            out.append((m.start(), m.end(), f))
    return sorted(out)


def extraer_vigencia(texto):
    """(desde, hasta) en ISO o None."""
    t = sin_acentos(texto)
    fechas = _todas_fechas(t)
    if not fechas:
        return None, None
    desde = hasta = None
    # "del X al Y" / "desde el X al/hasta el Y"
    for i in range(len(fechas) - 1):
        a, b = fechas[i], fechas[i + 1]
        entre = t[a[1]:b[0]]
        antes = t[max(0, a[0] - 25):a[0]]
        if re.fullmatch(r"\s*(al|hasta(?: el)?|y el|-)\s*", entre) and re.search(r"(del|desde(?: el)?|entre(?: el)?|vigencia:?)\s*$", antes):
            return a[2], b[2]
    for s, e, f in fechas:
        antes = t[max(0, s - 40):s]
        if re.search(r"(hasta|vence|vigencia|vigente|valid[oa]|termino|finaliza|al)\b[^.\n]*$", antes):
            hasta = f
            break
    if hasta is None:
        hasta = max(f for _, _, f in fechas)
    for s, e, f in fechas:
        antes = t[max(0, s - 25):s]
        if re.search(r"(desde|a partir del?|inicia)\b[^.\n]*$", antes) and f != hasta:
            desde = f
            break
    return desde, hasta


def extraer_codigo(texto):
    """Código promocional público (ej. 'ingresa el código CLAROTH')."""
    for m in re.finditer(r"[cC][oó]digo(?: promocional| de descuento| del cup[oó]n)?\s*[:\"“'«]?\s*[\"“'«]?"
                         r"([A-Z0-9][A-Z0-9_\-]{3,24})\b", texto or ""):
        cod = m.group(1)
        if re.search(r"[A-Z]", cod) and cod not in {"QR", "CLARO", "WOM", "ENTEL", "PRIME"}:
            return cod
    return None


def get(url, **kw):
    r = requests.get(url, headers=kw.pop("headers", UA), timeout=TIMEOUT, **kw)
    r.raise_for_status()
    return r


def guardar(fuente, nombre, items):
    if not items:
        raise RuntimeError("0 beneficios extraídos: no se sobrescribe el JSON anterior")
    ids = [i["id"] for i in items]
    if len(ids) != len(set(ids)):
        raise RuntimeError("ids duplicados")
    for it in items:
        assert it["categoria"] in CATEGORIAS, it
    datos = {"fuente": fuente, "nombre": nombre,
             "actualizado": datetime.now().replace(microsecond=0).isoformat(),
             "items": items}
    carpeta = os.path.join(BASE_DIR, "datos")
    os.makedirs(carpeta, exist_ok=True)
    destino = os.path.join(carpeta, f"{fuente}.json")
    tmp = destino + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(tmp, destino)
    print(f"{fuente}: {len(items)} beneficios -> {destino}")


def item(**kw):
    base = {"id": "", "comercio": "", "titulo": "", "pct": None, "detalle": "",
            "categoria": "otros", "subcategoria": "", "dias": [], "modalidad": [],
            "medio": "", "tope": "", "desde": None, "hasta": None, "url": "",
            "imagen": "", "regiones": []}
    base.update(kw)
    return base


def extraer_tope(texto):
    m = re.search(r"(tope(?: de| m[aá]ximo(?: de)?)?(?: descuento)?:?\s*\$\s?[\d.]+[^.\n;|]{0,50})", texto or "", re.I)
    if not m:
        m = re.search(r"(m[aá]ximo(?: de)? (?:descuento )?\$\s?[\d.]+[^.\n;|]{0,50})", texto or "", re.I)
    return m.group(1).strip()[:120] if m else ""


def main_seguro(fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
# ---------------------------------------------------------------------------
from concurrent.futures import ThreadPoolExecutor

FUENTE = "wom"
NOMBRE = "WOM Beneficios"
LISTADO = "https://www.wom.cl/beneficios/"
MEDIO = "Clientes WOM (cupón en App WOM / MiWOM)"

MAPA_CAT = {
    "tiendas": "otros", "servicios": "servicios", "convenio": "otros",
    "gastronomia": "comida", "entretenimiento": "entretencion",
    "belleza y salud": "belleza_salud",
}
GENERICAS = ("tiendas", "servicios", "convenio", "")


def _texto(html):
    return re.sub(r"\s+", " ", limpiar(html)).strip()


def parsear_listado(html):
    out = {}
    # grilla con categoría
    for m in re.finditer(r'<a href="(marcas/[^"]+)"\s*class="filter-item[^"]*"\s*data-category="([^"]*)"(.*?)</a>',
                         html, re.S):
        slug = m.group(1).strip("/").split("/")[-1]
        cuerpo = m.group(3)
        alt = re.search(r'alt="([^"]*)"', cuerpo)
        info = re.search(r'<p[^>]*box-info[^>]*>(.*?)</p>', cuerpo, re.S)
        img = re.search(r'<img[^>]*src="([^"]+)"', cuerpo)
        out[slug] = {"slug": slug, "cat": unescape(m.group(2)),
                     "comercio": unescape(alt.group(1)) if alt else "",
                     "resumen": _texto(info.group(1)) if info else "",
                     "imagen": img.group(1) if img else ""}
    # banners del carrusel que no estén en la grilla
    for m in re.finditer(r'href="(marcas/[^"]+)"', html):
        slug = m.group(1).strip("/").split("/")[-1]
        out.setdefault(slug, {"slug": slug, "cat": "", "comercio": "", "resumen": "", "imagen": ""})
    return list(out.values())


def parsear_ficha(slug):
    url = f"{LISTADO}marcas/{slug}/"
    r = get(url)
    html = r.content.decode("utf-8", "replace")
    ini = html.find("</header>")
    fin = html.find('<footer id="main-footer"')
    cuerpo = html[ini:fin if fin > 0 else None]
    cuerpo = re.sub(r"<script.*?</script>|<style.*?</style>", "", cuerpo, flags=re.S)

    def uno(pat):
        m = re.search(pat, cuerpo, re.S)
        return _texto(m.group(1)) if m else ""

    promo = re.search(r'<article class="box-promo.*?(?=<section id="promoSegment")', cuerpo, re.S)
    promo = promo.group(0) if promo else ""
    h3 = re.findall(r"<h3[^>]*>(.*?)</h3>", promo, re.S)
    ps = re.findall(r'<p class="font-16-px">(.*?)</p>', promo, re.S)
    pasos = [_texto(x) for x in re.findall(r'<div class="num[^"]*">(.*?)</div>', cuerpo, re.S)]
    links_pasos = re.findall(r'<div class="num[^"]*">\s*<p>[^<]*<a[^>]*href="(https?://[^"]+)"', cuerpo)
    seccion_pasos = cuerpo[cuerpo.find('class="steps'):cuerpo.find("Condiciones del descuento")]
    presencial_bloque = ("Si la compra es presencial" in cuerpo
                         or "#icon-store" in seccion_pasos)
    online_bloque = "#icon-onlinestore" in seccion_pasos
    cond = re.search(r"Condiciones del descuento:</h3>\s*<p[^>]*>(.*?)</p>", cuerpo, re.S)
    cond = _texto(cond.group(1)).replace("No olvides leer esto:", "").strip() if cond else ""
    img = re.search(r'<img class="h-md-auto[^"]*" src="([^"]+)"', promo)
    titulo_pag = re.search(r"<title>(.*?)</title>", html, re.S)
    return {
        "url": r.url if r.url.endswith("/") else url,
        "h1": uno(r"<h1[^>]*>(.*?)</h1>"),
        "h2": uno(r"</h1>\s*<h2[^>]*>(.*?)</h2>"),
        "valido": uno(r'<p class="valido[^"]*">(.*?)</p>'),
        "oferta_titulo": _texto(h3[0]) if h3 else "",
        "oferta_texto": " ".join(_texto(p) for p in ps),
        "pasos": pasos, "web": links_pasos[0] if links_pasos else "",
        "presencial": presencial_bloque, "online": online_bloque, "condiciones": cond,
        "imagen": img.group(1) if img else "",
        "title": _texto(titulo_pag.group(1)) if titulo_pag else "",
    }


def comercio_de(base, f):
    if base["comercio"]:
        return base["comercio"]
    m = re.match(r"Descuentos? en (.+?) \|", f.get("title", ""))
    if m:
        return m.group(1).strip()
    return base["slug"].replace("-", " ").title()


def _frases(texto):
    return [x.strip() for x in re.split(r"(?<=[.!])\s+", texto or "") if x.strip()]


def _tiene_beneficio(t):
    return extraer_pct(t) is not None or "$" in (t or "")


def construir(base, f):
    comercio = comercio_de(base, f)
    of_t, of_x = f["oferta_titulo"], f["oferta_texto"]
    cond = f["condiciones"]
    frases_cond = [x for x in _frases(cond) if not re.match(r"vigencia", x, re.I)]
    candidatos = [of_t, of_x] + [x for x in frases_cond if _tiene_beneficio(x)][:1] + [f["h2"]]
    titulo = next((c for c in candidatos if c and _tiene_beneficio(c)), of_t or f["h2"])
    # días: oferta/subtítulo; en condiciones solo frases que fijan días de uso
    dias = extraer_dias(" ".join([of_t, of_x, f["h2"]]))
    if not dias:
        frases_dias = [x for x in _frases(cond)
                       if re.search(r"todos los|v[aá]lido|solo los|s[oó]lo los|exclusivo los", x, re.I)
                       and not re.search(r"tarifa", x, re.I)]
        dias = extraer_dias(" ".join(frases_dias))
    if dias and not extraer_dias(titulo):
        extra = next((x for x in (of_t, of_x) if extraer_dias(x)), "")
        if extra and extra != titulo:
            titulo = f"{titulo} ({extra})"
    titulo = limpiar(titulo, 160)
    # (el h2 trae texto genérico "red de descuentos en comercios, restaurantes..." que
    #  daría falsos "presencial", por eso no se usa para la modalidad)
    mod_txt = " ".join([of_t, of_x, cond] + f["pasos"])
    modalidad = extraer_modalidad(mod_txt)
    if (f["web"] or f.get("online")) and "online" not in modalidad:
        modalidad.insert(0, "online")
    if f["presencial"] and "presencial" not in modalidad:
        modalidad.append("presencial")
    desde, hasta = extraer_vigencia(cond)
    _, hasta_v = extraer_vigencia(f["valido"])
    hasta = hasta_v or hasta
    if desde and hasta and desde > hasta:
        desde = None
    cat_sitio = sin_acentos(base["cat"])
    mapeada = MAPA_CAT.get(cat_sitio, "otros")
    if cat_sitio in GENERICAS:
        categoria = refinar_categoria("otros", comercio, f["h1"], f["h2"], of_x)
        if categoria == "otros":
            categoria = mapeada
    else:
        categoria = mapeada
    partes = [p for p in [f["h2"], f"{of_t}: {of_x}".strip(": "), cond] if p]
    detalle = " — ".join(partes)
    codigo = extraer_codigo(cond)
    if codigo:
        detalle = f"Código: {codigo}. " + detalle
    if f["web"]:
        detalle += f" Canje en: {f['web']}"
    return item(
        id=base["slug"], comercio=comercio, titulo=titulo,
        pct=extraer_pct(titulo, of_t, of_x, base["resumen"], cond),
        detalle=limpiar(detalle, 600), categoria=categoria, subcategoria=base["cat"],
        dias=dias, modalidad=modalidad, medio=MEDIO,
        tope=extraer_tope(cond), desde=desde, hasta=hasta, url=f["url"],
        imagen=base["imagen"] or f["imagen"],
    )


def main():
    html = get(LISTADO).content.decode("utf-8", "replace")
    bases = parsear_listado(html)
    if not bases:
        raise RuntimeError("no se encontraron beneficios en /beneficios (¿cambió el sitio?)")
    with ThreadPoolExecutor(max_workers=5) as ex:
        fichas = list(ex.map(lambda b: _seguro(parsear_ficha, b["slug"]), bases))
    hoy = date.today().isoformat()
    items = []
    for b, f in zip(bases, fichas):
        if not f:
            continue
        it = construir(b, f)
        if it["hasta"] and it["hasta"] < hoy:
            print(f"aviso: {it['id']} vencido ({it['hasta']}), se omite", file=sys.stderr)
            continue
        items.append(it)
    guardar(FUENTE, NOMBRE, items)


def _seguro(fn, arg):
    try:
        return fn(arg)
    except Exception as e:  # noqa: BLE001
        print(f"aviso: ficha {arg}: {e}", file=sys.stderr)
        return None


if __name__ == "__main__":
    main_seguro(main)
