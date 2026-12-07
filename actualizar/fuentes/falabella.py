"""Fuente: Banco Falabella / CMR Falabella (https://www.bancofalabella.cl/descuentos).

El sitio es Next.js (App Router). No expone un endpoint JSON público: los datos
de Contentful vienen serializados en el payload RSC (self.__next_f.push) dentro
del HTML. Este script:
  1. Descarga /descuentos (categoría "todos") y lee la lista de categorías.
  2. Descarga cada página de categoría (/descuentos/<slug>) para mapear beneficio -> categorías.
  3. Descarga la ficha de cada beneficio (/descuentos/detalle/<slug>), que trae
     commerceName, benefitsMode (Presencial/Online), discountDays, creditCards,
     legalText, relatedCategory, región y vigencia.
Escribe datos/falabella.json según ESQUEMA.md.

Uso (desde la carpeta actualizar/):  python fuentes/falabella.py
"""
import json
import os
import re
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests

BASE = "https://www.bancofalabella.cl"
LIST_URL = BASE + "/descuentos"
OUT = os.path.join("datos", "falabella.json")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TIMEOUT = 30
WORKERS = 6

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("America/Santiago")
except Exception:  # sin tzdata
    TZ = timezone(timedelta(hours=-3))

DIAS = {"lunes": 1, "martes": 2, "miercoles": 3, "jueves": 4, "viernes": 5,
        "sabado": 6, "domingo": 7}

# categoría del sitio -> nuestra categoría (None = meta-categoría, no decide)
CAT_MAP = {
    "restaurantes": "comida", "antojos": "comida",
    "viajes": "viajes", "transporte": "servicios",
    "entretencion": "entretencion", "salud": "belleza_salud",
    "belleza": "belleza_salud", "servicios": "servicios", "hogar": "hogar",
    "mascotas": "mascotas", "educacion": "educacion", "otros": "otros",
    "tiendas": "otros", "falabella.com": "otros", "fcom": "otros",
    "todos": None, "fpuntos": None, "elite": None, "regiones": None,
    "cuotas sin interes": None, "cuotas-sin-interes": None,
    "mercado": None,  # mezcla (Tottus, Sodimac, vinos, flores...): deciden las palabras clave
}
# prioridad cuando un beneficio está en varias categorías del sitio
CAT_PRIORIDAD = ["restaurantes", "antojos", "viajes", "mascotas", "educacion",
                 "salud", "belleza", "hogar", "entretencion", "transporte",
                 "servicios", "tiendas", "falabella.com", "fcom", "otros"]

# palabras clave (sobre comercio + título + subcategoría) para afinar
KW_CAT = [
    ("supermercado", r"\b(tottus|supermercado|jumbo|lider|unimarc|santa isabel)\b"),
    ("auto", r"\b(copec|shell|aramco|petrobras|bencina|combustible|autopista|tag|"
             r"neum[aá]tico|lubricentro|automotriz|estacionamiento|lavado de auto|car ?wash|taller)\b"),
    ("hogar", r"\b(sodimac|homecenter|home center|muebles|decoraci[oó]n|construcci[oó]n)\b"),
    ("tecnologia", r"\b(tecnolog[ií]a|celular|smartphone|notebook|computador|apple|samsung|"
                   r"gamer|videojuego|tablet)\b"),
    ("vestuario", r"\b(vestuario|ropa|zapatos|zapatillas|calzado|moda|outlet|sport|deportes?)\b"),
    ("entretencion", r"\b(cine|cinemark|cinepolis|concierto|teatro|entradas|parque|"
                     r"juegos|bowling|padel|p[aá]del|gimnasio)\b"),
    ("comida", r"\b(vinos?|vi[nñ]a|wine|chocolates?|dulceria|bar|helados?|cafe)\b"),
    ("viajes", r"\b(hotel|vuelos?|aerol[ií]nea|latam|sky|jetsmart|viajes?|turismo|"
               r"pasajes|caba[nñ]as)\b"),
    ("belleza_salud", r"\b(farmacia|cl[ií]nica|dental|[oó]ptica|salud|belleza|"
                      r"peluquer[ií]a|spa|est[eé]tica|cosm[eé]tica|perfume)\b"),
    ("comida", r"\b(restaurant[e]?|caf[eé]|cafeter[ií]a|sushi|pizza|helado|donut|"
               r"burger|hamburguesa|pasteler[ií]a|comida|delivery|rappi|pedidosya)\b"),
]


def norm(s):
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower().strip()


# ---------------------------------------------------------------- RSC parsing
def flight_of(html):
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html)
    return "".join(json.loads('"' + c + '"') for c in chunks)


_ROW = re.compile(rb"([0-9a-f]+):")


def parse_rows(fl):
    rows = {}
    b = fl.encode("utf-8")
    pos, n = 0, len(b)
    while pos < n:
        m = _ROW.match(b, pos)
        if not m:
            nl = b.find(b"\n", pos)
            if nl < 0:
                break
            pos = nl + 1
            continue
        rid = m.group(1).decode()
        pos = m.end()
        if b[pos:pos + 1] == b"T":  # texto con largo en bytes
            c = b.index(b",", pos)
            ln = int(b[pos + 1:c], 16)
            rows.setdefault(rid, b[c + 1:c + 1 + ln].decode("utf-8", "replace"))
            pos = c + 1 + ln
            continue
        nl = b.find(b"\n", pos)
        if nl < 0:
            nl = n
        line = b[pos:nl].decode("utf-8", "replace")
        # el HTML puede traer el stream RSC repetido: se queda con la primera aparición
        if line[:1] in ("I", "H", "E"):
            rows.setdefault(rid, line)
        else:
            try:
                val = json.loads(line)
            except ValueError:
                val = line
            if rid not in rows or isinstance(rows[rid], str) and not isinstance(val, str):
                rows[rid] = val
        pos = nl + 1
    return rows


def deref(rows, v, depth=0):
    while (isinstance(v, str) and len(v) > 1 and v[0] == "$" and v[1] not in "$LS@"
           and depth < 30):
        depth += 1
        parts = v[1:].split(":")
        if parts[0] not in rows:
            return v
        cur = rows[parts[0]]
        try:
            for p in parts[1:]:
                cur = deref(rows, cur, depth)
                if p == "props" and isinstance(cur, list) and len(cur) == 4 and cur[0] == "$":
                    cur = cur[3]  # elemento React ["$", tipo, key, props]
                else:
                    cur = cur[int(p)] if isinstance(cur, list) else cur[p]
        except (KeyError, IndexError, ValueError, TypeError):
            return v
        v = cur
    return v


def resolve(rows, v, depth=0):
    if depth > 40:
        return v
    v = deref(rows, v)
    if isinstance(v, list):
        return [resolve(rows, x, depth + 1) for x in v]
    if isinstance(v, dict):
        return {k: resolve(rows, x, depth + 1) for k, x in v.items()}
    return v


def find_key(o, key, out):
    if isinstance(o, dict):
        if key in o:
            out.append(o)
        for x in o.values():
            find_key(x, key, out)
    elif isinstance(o, list):
        for x in o:
            find_key(x, key, out)
    return out


def page_objects(html, key):
    rows = parse_rows(flight_of(html))
    hits = []
    for r in rows.values():
        find_key(r, key, hits)
    return rows, hits


# ---------------------------------------------------------------- HTTP
SES = requests.Session()
SES.headers.update({"User-Agent": UA, "Accept-Language": "es-CL,es;q=0.9",
                    "Accept": "text/html,application/xhtml+xml"})


def get(url, tries=3):
    last = None
    for _ in range(tries):
        try:
            r = SES.get(url, timeout=TIMEOUT)
            if r.status_code == 200:
                r.encoding = "utf-8"
                return r.text
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            last = str(e)
    raise RuntimeError(f"{url}: {last}")


def list_cards(html, slug):
    rows, hits = page_objects(html, "benefitCardsData")
    cards = []
    for h in hits:
        if h.get("slug") not in (None, slug):
            continue
        data = resolve(rows, h["benefitCardsData"])
        if isinstance(data, list):
            cards.extend(c for c in data if isinstance(c, dict) and "benefitCard" in c)
    return rows, cards


def categories(rows):
    hits = []
    for r in rows.values():
        find_key(r, "categories", hits)
    for h in hits:
        cats = resolve(rows, h["categories"])
        if isinstance(cats, list) and cats and isinstance(cats[0], dict) and "categorySlug" in cats[0]:
            return [(c["categoryName"], c["categorySlug"]) for c in cats]
    return []


def detail(url):
    try:
        html = get(url)
    except RuntimeError:
        return None
    rows, hits = page_objects(html, "benefitData")
    for h in hits:
        bd = resolve(rows, h["benefitData"])
        if isinstance(bd, dict) and bd.get("cardUrl"):
            return bd
    return None


# ---------------------------------------------------------------- extracción
def rich_text(n):
    if isinstance(n, dict):
        if n.get("nodeType") == "text":
            return n.get("value", "")
        t = "".join(rich_text(c) for c in n.get("content", []))
        if n.get("nodeType", "").startswith(("paragraph", "heading", "list-item")):
            t = t.strip() + "\n"
        return t
    if isinstance(n, list):
        return "".join(rich_text(c) for c in n)
    return ""


def clean(s):
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


def dias_de_lista(lst):
    out = sorted({DIAS[norm(d)] for d in (lst or []) if norm(d) in DIAS})
    return [] if len(out) == 7 else out


def dias_de_texto(t):
    t = norm(t)
    if re.search(r"todos los dias|de lunes a domingo|cualquier dia", t):
        return []
    s = set()
    if re.search(r"fines? de semana", t):
        s |= {6, 7}
    m = re.search(r"de (lunes|martes|miercoles|jueves|viernes|sabado|domingo)s? a "
                  r"(lunes|martes|miercoles|jueves|viernes|sabado|domingo)", t)
    if m:
        a, b = DIAS[m.group(1)], DIAS[m.group(2)]
        s |= set(range(a, b + 1)) if a <= b else set()
    for d, i in DIAS.items():
        if re.search(r"\b" + d + r"s?\b", t):
            s.add(i)
    out = sorted(s)
    return [] if len(out) == 7 else out


def modalidad(modes, texto):
    out = set()
    for m in modes or []:
        m = norm(m)
        if "presencial" in m or "tienda" in m or "local" in m:
            out.add("presencial")
        if "online" in m or "web" in m or "app" in m or "digital" in m:
            out.add("online")
    if not out:
        t = norm(texto)
        if re.search(r"presencial|en tienda|en local|locales|restaurante|sucursal", t):
            out.add("presencial")
        if re.search(r"\bonline\b|en linea|sitio web|\bweb\b|\bapp\b|\.cl\b|\.com\b|codigo|cupon", t):
            out.add("online")
    return [m for m in ("presencial", "online") if m in out]


def pct_de(*textos, discount=None):
    """% desde los textos de la tarjeta; el campo `discount` solo si el texto habla de dcto."""
    for t in textos:
        m = re.search(r"(?<![\d.,])(\d{1,3})\s*%", t or "")
        if m and 0 < int(m.group(1)) <= 100:
            return int(m.group(1))
    todo = norm(" ".join(t or "" for t in textos))
    if (isinstance(discount, (int, float)) and 1 < discount <= 100
            and re.search(r"dcto|descuento|dscto", todo) and "$" not in todo
            and not re.search(r"cuotas|fpuntos|\bmin\b", todo)):
        return int(discount)
    return None


def fecha(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        m = re.match(r"\d{4}-\d{2}-\d{2}", s)
        return m.group(0) if m else None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(TZ).date().isoformat()


def tope_de(texto, bottom):
    m = re.search(r"tope[^.\n]{0,40}?\$\s?[\d.]+", texto, re.I)
    if m:
        return clean(m.group(0))[:80].capitalize()
    if re.search(r"sin tope", (bottom or "") + " " + texto, re.I):
        return "Sin tope"
    return ""


def categoria(site_cats, comercio, titulo, sub):
    cn = [norm(c) for c in site_cats]
    especificas = {CAT_MAP.get(c) for c in cn if CAT_MAP.get(c)}
    base = None
    if len(especificas) <= 2:  # en 3+ categorías = beneficio "paraguas": no decide
        for p in CAT_PRIORIDAD:
            if p in cn:
                base = CAT_MAP.get(p)
                break
    texto = norm(" ".join([comercio, titulo, sub]))
    # comida (restaurantes/antojos) es confiable desde el sitio
    if base == "comida":
        return base
    for cat, rx in KW_CAT:
        if re.search(rx, texto):
            if base in (None, "otros", "servicios") or cat in ("supermercado", "auto"):
                return cat
    return base or "otros"


TODAS_REGIONES = 15  # (el sitio repite "de Maule"/"del Maule")


def build(card, det, site_cats):
    bc = card.get("benefitCard", {}) if card else {}
    det = det or {}
    url_rel = det.get("cardUrl") or bc.get("linkUrl") or ""
    url_rel = url_rel.strip()
    slug = re.sub(r"[^a-z0-9-]+", "-", norm(url_rel.rstrip("/").split("/")[-1])).strip("-")
    comercio = clean(det.get("commerceName") or det.get("benefitTitle")
                     or (card or {}).get("benefitTitle") or bc.get("title"))
    card_title = clean(det.get("cardTitle") or bc.get("title"))
    card_desc = clean(det.get("cardDescription") or bc.get("description"))
    top = clean(det.get("topDiscountText") or bc.get("topDiscountText"))
    center = clean(det.get("centerDiscountText") or bc.get("centerDiscountText"))
    bottom = clean(det.get("bottomDiscountText") or bc.get("bottomDiscountText"))
    oferta = re.sub(r"\${2,}", "$", clean(f"{top} {center} {bottom}"))
    titulo = card_title
    if oferta and norm(oferta) not in norm(card_title):
        titulo = f"{card_title}: {oferta}" if card_title else oferta
    if card_desc:
        titulo = f"{titulo} ({card_desc})"

    banner = rich_text(det.get("detailBanner1")) if det.get("detailBanner1") else ""
    banner = re.sub(r"^\s*Sigue estos pasos\s*", "", banner, flags=re.I)
    legal = clean(det.get("legalText"))
    detalle = clean(banner)
    if legal:
        detalle = f"{detalle} | {legal}" if detalle else legal
    if len(detalle) > 600:
        detalle = detalle[:597].rsplit(" ", 1)[0] + "..."

    texto_all = " ".join([card_title, card_desc, oferta, banner, legal])
    discount = det.get("discount", (card or {}).get("discount"))
    pct = pct_de(center, oferta, card_title, card_desc, discount=discount)

    dlist = det.get("discountDays") or bc.get("discountDays") or (card or {}).get("discountDays")
    if isinstance(dlist, list) and dlist:
        dias = dias_de_lista(dlist)
    else:
        dias = dias_de_texto(card_desc + " " + banner)

    mod = modalidad(det.get("benefitsMode"), " ".join([card_desc, banner]))
    # la bajada de la tarjeta ("Presencial y online", "Exclusivo online", "Presencial en
    # totem y app") complementa el campo del sitio; si dice "exclusivo X" manda ella
    nd = norm(card_desc)
    m_ex = re.search(r"exclusivo (presencial|online)", nd)
    if m_ex:
        mod = [m_ex.group(1)]
    else:
        extra = modalidad(None, card_desc) if card_desc else []
        if re.search(r"\bpresencial\b", nd):
            extra = sorted(set(extra) | {"presencial"})
        mod = [m for m in ("presencial", "online") if m in set(mod) | set(extra)]
    if not mod and det.get("app"):
        mod = ["online"]

    cards_req = det.get("creditCards") or (card or {}).get("creditCards") or []
    medio = ", ".join(dict.fromkeys(clean(c) for c in cards_req if c))
    if det.get("eliteTag") or bc.get("eliteTag"):
        medio = (medio + " (exclusivo Elite)").strip()

    regs = det.get("region") or (card or {}).get("region") or []
    regs = [clean(r) for r in regs if isinstance(r, str)]
    if len(set(regs)) >= TODAS_REGIONES:
        regs = []

    rel = det.get("relatedCategory") or []
    all_cats = list(dict.fromkeys([*rel, *site_cats]))
    especificas = [c for c in all_cats if CAT_MAP.get(norm(c), "x") is not None]
    sub = especificas[0] if especificas else (all_cats[0] if all_cats else "")
    qf = [q for q in (card or {}).get("quickFilters") or [] if isinstance(q, str) and len(q) > 2]
    if qf and not sub:
        sub = qf[0]

    logo = det.get("cardLogo") or bc.get("logoCard") or det.get("cardImage") or bc.get("imageCard") or ""
    if logo.startswith("//"):
        logo = "https:" + logo

    return {
        "id": slug,
        "comercio": comercio,
        "titulo": titulo,
        "pct": pct,
        "detalle": detalle,
        "categoria": categoria(all_cats, comercio, card_title + " " + card_desc, sub),
        "subcategoria": sub,
        "dias": dias,
        "modalidad": mod,
        "medio": medio,
        "tope": tope_de(texto_all, bottom),
        "desde": fecha(det.get("initDate") or bc.get("initDate")),
        "hasta": fecha(det.get("endDate") or bc.get("endDate") or (card or {}).get("limitDate")),
        "url": BASE + url_rel if url_rel.startswith("/") else url_rel,
        "imagen": logo,
        "regiones": sorted(set(regs)),
    }


def main():
    html = get(LIST_URL)
    rows, cards = list_cards(html, "todos")
    cats = categories(rows)
    if not cards:
        raise RuntimeError("No se encontraron beneficios en /descuentos (¿cambió el sitio?)")

    by_url = {}
    site_cats = {}
    for c in cards:
        u = c["benefitCard"]["linkUrl"]
        by_url.setdefault(u, c)
        site_cats.setdefault(u, [])

    def fetch_cat(item):
        name, slug = item
        try:
            _, cc = list_cards(get(f"{LIST_URL}/{slug}"), slug)
        except RuntimeError as e:
            print(f"  aviso: categoría {slug}: {e}", file=sys.stderr)
            cc = []
        return name, cc

    with ThreadPoolExecutor(WORKERS) as ex:
        for name, cc in ex.map(fetch_cat, [c for c in cats if c[1] != "todos"]):
            print(f"  categoría {name}: {len(cc)}")
            for c in cc:
                u = c["benefitCard"]["linkUrl"]
                by_url.setdefault(u, c)
                lst = site_cats.setdefault(u, [])
                if name not in lst:
                    lst.append(name)

    urls = [u for u in by_url if "/descuentos/detalle/" in u]
    print(f"Beneficios únicos: {len(urls)}; descargando fichas...")
    with ThreadPoolExecutor(WORKERS) as ex:
        dets = list(ex.map(lambda u: detail(BASE + u if u.startswith("/") else u), urls))
    fallidos = sum(1 for d in dets if d is None)
    for u, d in zip(urls, dets):
        if d is None:
            print(f"  aviso: sin ficha (se usan datos de la tarjeta): {u}", file=sys.stderr)
    if fallidos > len(urls) * 0.3:
        raise RuntimeError(f"Fallaron {fallidos}/{len(urls)} fichas; no se sobrescribe el JSON")

    hoy = datetime.now(TZ).date().isoformat()
    items, seen = [], set()
    for u, d in zip(urls, dets):
        it = build(by_url[u], d, site_cats.get(u, []))
        if it["id"] in seen:
            continue
        if it["hasta"] and it["hasta"] < hoy:
            continue  # vencido
        seen.add(it["id"])
        items.append(it)

    if not items:
        raise RuntimeError("0 beneficios procesados; no se sobrescribe el JSON")

    out = {"fuente": "falabella", "nombre": "Falabella CMR",
           "actualizado": datetime.now().replace(microsecond=0).isoformat(),
           "items": items}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    print(f"OK: {len(items)} beneficios -> {OUT} (fichas fallidas: {fallidos})")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"ERROR falabella: {e}", file=sys.stderr)
        sys.exit(1)
