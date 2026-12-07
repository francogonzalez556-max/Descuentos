"""Fuente: Club Entel (https://www.entel.cl/beneficios).

El listado completo (pestaña "Todos") viene renderizado en el HTML de /beneficios
(web components <ads-card-general> con data-tags = días y eds-data = categoría).
Cada ficha /beneficios/descuentos/<slug> trae la bajada, tarjetas de oferta y el
modal de "Términos y condiciones" (vigencia, modalidad, restricciones).
No existe un endpoint JSON público para el listado: se parsea el HTML con requests.

Uso: python fuentes/entel.py  (desde la carpeta actualizar/)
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

FUENTE = "entel"
NOMBRE = "Club Entel"
LISTADO = "https://www.entel.cl/beneficios"
MEDIO = "Clientes Entel (cupón en App Entel)"

MAPA_CAT = {
    "comida": "comida", "deportes": "otros", "mascotas": "mascotas",
    "bienestar": "belleza_salud", "tiendas": "otros", "entretencion": "entretencion",
    "sostenibilidad": "otros", "viajes": "viajes", "eventos": "entretencion",
}


def _attr(html, nombre):
    m = re.search(nombre + r"""\s*=\s*(['"])(.*?)\1""", html, re.S)
    return unescape(m.group(2)) if m else ""


def parsear_listado(html):
    a = html.find('data-panel="todos"')
    if a < 0:
        raise RuntimeError("no se encontró el panel 'todos' en /beneficios (¿cambió el sitio?)")
    b = html.find("data-panel=", a + 20)
    seg = html[a:b if b > 0 else None]
    m_total = re.search(r'\*\*(\d+)\*\* opciones disponibles', seg)
    cards = re.split(r'<div class="benefit-card\b', seg)[1:]
    out, vistos = [], set()
    for c in cards:
        tags = re.match(r'[^>]*data-tags="([^"]*)"', c)
        tags = tags.group(1) if tags else ""
        titulo = re.search(r'<ads-text slot="title" eds-text="([^"]*)"', c)
        texto = re.search(r'<ads-text slot="text" eds-text="([^"]*)"', c)
        href = re.search(r'<ads-anchor[^>]*eds-href="([^"]*)"', c)
        img = re.search(r'ads-sources=\'\[\{"src":"([^"]+)"', c)
        datos = re.search(r"<ads-anchor[^>]*eds-data='([^']*)'", c)
        cat = ""
        if datos:
            try:
                cat = json.loads(datos.group(1)).get("category", "")
            except ValueError:
                cat = ""
        if not (titulo and href):
            continue
        url = href.group(1)
        if url.startswith("/"):
            url = "https://www.entel.cl" + url
        if url in vistos:
            continue
        vistos.add(url)
        out.append({
            "comercio": unescape(titulo.group(1)).strip(),
            "texto": limpiar(texto.group(1) if texto else ""),
            "tags": tags, "url": url, "imagen": img.group(1) if img else "",
            "cat": cat,
        })
    if m_total and int(m_total.group(1)) != len(out):
        print(f"aviso: el sitio dice {m_total.group(1)} beneficios y se leyeron {len(out)}",
              file=sys.stderr)
    return out


def parsear_ficha(url):
    try:
        html = get(url).content.decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        print(f"aviso: ficha {url}: {e}", file=sys.stderr)
        return {}
    res = {}
    m = re.search(r"<andino-beneficios[^>]*>", html, re.S)
    if m:
        tag = m.group(0)
        cap = re.search(r"eds-(?:caption|detail)='\s*\{\s*\"text\":\"(.*?)\"", tag, re.S)
        res["caption"] = limpiar(cap.group(1)) if cap else ""
        card = re.search(r"eds-card='(\[.*?\])'", tag, re.S)
        ofertas = []
        if card:
            try:
                for o in json.loads(card.group(1)):
                    ofertas.append(limpiar(f"{o.get('title', '')}: {o.get('text', '')}").strip(": "))
            except ValueError:
                pass
        res["ofertas"] = ofertas
    modal = re.search(r'<div class="modal-text">(.*?)</andino-modal-passive>', html, re.S)
    res["terminos"] = limpiar(modal.group(1)) if modal else ""
    return res


def _una_linea(s):
    s = re.sub(r"\\+n", " ", unescape(unescape(s or ""))).replace("**", "")
    return re.sub(r"\s+", " ", s).strip()


def construir(base, ficha):
    es_evento = "/eventos/" in base["url"]
    slug = base["url"].rstrip("/").split("/beneficios/")[-1]
    slug = slug.replace("descuentos/", "").replace("/", "-")
    ofertas = [_una_linea(o) for o in (ficha.get("ofertas") or [])]
    terminos = ficha.get("terminos", "")
    caption = _una_linea(ficha.get("caption", ""))
    texto = _una_linea(base["texto"])
    if es_evento:
        titulo = f"Preventa/venta exclusiva clientes Entel: {texto}" if texto else "Preventa exclusiva clientes Entel"
    else:
        titulo = texto or caption or base["comercio"]
    partes = []
    if caption and caption.lower() not in titulo.lower():
        partes.append(caption)
    if ofertas:
        partes.append(" | ".join(ofertas))
    if terminos:
        partes.append(terminos.replace("\n", " "))
    detalle = limpiar(" — ".join(partes), 600)

    if es_evento:
        # preventas: las fechas son la ventana de venta, no días recurrentes
        dias = []
        modalidad = ["online"]
        desde, hasta = extraer_vigencia(terminos)
        categoria = "entretencion"
    else:
        # días: texto de la tarjeta > data-tags del sitio > términos
        dias = extraer_dias(titulo)
        if not dias and not re.search(r"todos los d[ií]as", titulo, re.I):
            tags = {DIAS[sin_acentos(x.strip())] for x in base["tags"].split(",")
                    if sin_acentos(x.strip()) in DIAS}
            if not tags:
                dias = extraer_dias(caption + " " + terminos)
            elif len(tags) < 7 and not re.search(r"lunes a domingo|todos los d[ií]as",
                                                 sin_acentos(terminos)):
                dias = sorted(tags)
        modalidad = extraer_modalidad(" ".join([titulo, caption, " ".join(ofertas), terminos]))
        desde, hasta = extraer_vigencia(terminos)
        cat_sitio = sin_acentos(base["cat"])
        mapeada = MAPA_CAT.get(cat_sitio, "otros")
        # categorías del sitio genéricas: se afinan por palabras clave
        if cat_sitio in ("tiendas", "sostenibilidad", "deportes", "viajes", ""):
            categoria = refinar_categoria("otros", base["comercio"], titulo, caption)
            if categoria == "otros":
                categoria = "entretencion" if cat_sitio == "deportes" else mapeada
        else:
            categoria = mapeada
    pct = extraer_pct(titulo, caption)
    if pct is None:
        # solo si las ofertas de la ficha coinciden en un único %
        vals = {extraer_pct(o) for o in ofertas} - {None}
        pct = vals.pop() if len(vals) == 1 else None
    if desde and hasta and desde > hasta:
        desde = None
    codigo = extraer_codigo(terminos)
    if codigo:
        detalle = limpiar(f"Código: {codigo}. " + detalle, 600)
    return item(
        id=slug, comercio=_una_linea(base["comercio"]), titulo=titulo,
        pct=pct,
        detalle=detalle, categoria=categoria,
        subcategoria=base["cat"].capitalize() if base["cat"] else "",
        dias=dias, modalidad=modalidad, medio=MEDIO,
        tope=extraer_tope(" | ".join([titulo] + ofertas + [terminos])),
        desde=desde, hasta=hasta, url=base["url"], imagen=base["imagen"],
    )


def main():
    html = get(LISTADO).content.decode("utf-8", "replace")
    bases = parsear_listado(html)
    if not bases:
        raise RuntimeError("no se encontraron tarjetas de beneficios")
    with ThreadPoolExecutor(max_workers=6) as ex:
        fichas = list(ex.map(lambda b: parsear_ficha(b["url"]), bases))
    items = [construir(b, f) for b, f in zip(bases, fichas)]
    guardar(FUENTE, NOMBRE, items)


if __name__ == "__main__":
    main_seguro(main)
