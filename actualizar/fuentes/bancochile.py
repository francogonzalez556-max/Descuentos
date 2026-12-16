"""Fuente: Banco de Chile / Banco Edwards (beneficios para clientes).

El sitio https://sitiospublicos.bancochile.cl/personas/beneficios es una SPA protegida
por Incapsula, pero el propio sitio consume un endpoint JSON público (CMS) que sí
responde a requests simples:

    GET https://sitiospublicos.bancochile.cl/api/content/spaces/personas/types/beneficios/entries
        ?per_page=100&page=N

Devuelve TODOS los beneficios vigentes (todas las categorías), paginados, con
meta.total_entries / total_pages. Cada entrada trae: tags (días, regiones, comunas,
campañas), categoría, Tipo Beneficio ("40%; dto."), Extracto ("martes presencial"),
Vigencia (texto), Descripcion (HTML), Sucursales, Tarjetas Permitidas, unpublish_at, etc.

Uso (desde la carpeta actualizar/):  python fuentes/bancochile.py
Escribe datos/bancochile.json según ESQUEMA.md.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import requests

FUENTE = "bancochile"
NOMBRE = "Banco de Chile"
BASE = "https://sitiospublicos.bancochile.cl"
API = BASE + "/api/content/spaces/personas/types/beneficios/entries"
DETALLE = BASE + "/personas/beneficios/detalle/{slug}"
PER_PAGE = 100
TIMEOUT = 60
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "es-CL,es;q=0.9",
    "Referer": BASE + "/personas/beneficios",
}

ROOT = Path(__file__).resolve().parent.parent  # carpeta actualizar/
SALIDA = ROOT / "datos" / f"{FUENTE}.json"


# --------------------------------------------------------------------------- utilidades
def sin_acentos(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", sin_acentos(s).lower()).strip()


def html_a_lineas(h: str) -> list[str]:
    """Convierte el HTML de la descripción a una lista de líneas/bullets en texto plano."""
    if not h:
        return []
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    t = re.sub(r"(?i)<\s*(br|/p|/li|/ul|/ol|/h\d|/div|li)[^>]*>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t).replace("\xa0", " ")
    lineas = [re.sub(r"\s+", " ", x).strip(" \t-•·") for x in t.split("\n")]
    return [x for x in lineas if x]


def limpiar(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(s or "").replace("\xa0", " ")).strip()


# --------------------------------------------------------------------------- descarga
def get_json(sess: requests.Session, params: dict) -> dict:
    ultimo = None
    for intento in range(4):
        try:
            r = sess.get(API, params=params, headers=HEADERS, timeout=TIMEOUT)
            if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
                return r.json()
            ultimo = f"HTTP {r.status_code} ({r.headers.get('content-type')}): {r.text[:200]!r}"
        except (requests.RequestException, ValueError) as e:
            ultimo = repr(e)
        time.sleep(2 + 3 * intento)
    raise RuntimeError(f"No se pudo leer {API} {params}: {ultimo}")


def descargar() -> list[dict]:
    sess = requests.Session()
    entradas: dict[str, dict] = {}
    primera = get_json(sess, {"per_page": PER_PAGE, "page": 1})
    meta = primera.get("meta", {})
    total = int(meta.get("total_entries") or 0)
    paginas = int(meta.get("total_pages") or 1)
    for e in primera.get("entries", []):
        entradas[e["meta"]["uuid"]] = e
    for p in range(2, paginas + 1):
        d = get_json(sess, {"per_page": PER_PAGE, "page": p})
        for e in d.get("entries", []):
            entradas[e["meta"]["uuid"]] = e
    if not entradas:
        raise RuntimeError("La API respondió sin beneficios")
    if total and len(entradas) < total * 0.95:
        raise RuntimeError(f"Descarga incompleta: {len(entradas)} de {total}")
    print(f"Descargadas {len(entradas)} entradas (API informa {total}, {paginas} páginas)")
    return list(entradas.values())


# --------------------------------------------------------------------------- días
DIAS = {"lunes": 1, "martes": 2, "miercoles": 3, "jueves": 4, "viernes": 5,
        "sabado": 6, "sabados": 6, "domingo": 7, "domingos": 7}
_DIA_RE = r"(lunes|martes|miercoles|jueves|viernes|sabados?|domingos?)"
TODOS = set(range(1, 8))


def dias_de_texto(texto: str) -> set[int]:
    t = norm(texto)
    if not t:
        return set()
    if re.search(r"todos los dias|todos los dias de la semana|lunes a domingo|7 dias", t):
        return set(TODOS)
    res: set[int] = set()
    if re.search(r"fin(es)? de semana", t):
        res |= {6, 7}
    for a, b in re.findall(_DIA_RE + r"\s+(?:a|al|hasta)\s+" + _DIA_RE, t):
        i, j = DIAS[a], DIAS[b]
        res |= set(range(i, j + 1)) if i <= j else set(range(i, 8)) | set(range(1, j + 1))
    t2 = re.sub(_DIA_RE + r"\s+(?:a|al|hasta)\s+" + _DIA_RE, " ", t)
    for d in re.findall(r"\b" + _DIA_RE + r"\b", t2):
        res.add(DIAS[d])
    return res


def dias_de_tags(tags: list[str]) -> set[int]:
    res = set()
    for tg in tags:
        for x in tg.split(";"):
            x = norm(x)
            if x in DIAS:
                res.add(DIAS[x])
            elif x == "todos-los-dias":
                res |= TODOS
    return res


def calcular_dias(f: dict, tags: list[str], lineas: list[str]) -> list[int]:
    """Prioridad: Extracto (lo que muestra el sitio) > tags de días > texto de la descripción."""
    ext = dias_de_texto(f.get("Extracto", ""))
    tg = dias_de_tags(tags)
    if ext:
        dias = ext
        # Si el extracto dice p.ej. "martes" pero los tags dicen "martes y jueves"
        # y la descripción confirma, usar la unión validada por la descripción.
        if tg and tg != ext and tg > ext:
            desc = dias_de_texto(" ".join(lineas[:6]))
            if desc and desc >= tg:
                dias = tg
    elif tg:
        dias = tg
    else:
        dias = set()
        for ln in lineas:
            if re.search(r"\d+\s*%|dto|descuento|cuotas", ln, re.I):
                dias = dias_de_texto(ln)
                if dias:
                    break
    if not dias or dias >= TODOS:
        return []
    return sorted(dias)


# --------------------------------------------------------------------------- modalidad
ONLINE_RE = re.compile(
    r"\bonline\b|on line|en linea|sitio web|pagina web|\bweb\b|\bapp\b|aplicacion|e-?commerce|"
    r"tienda virtual|internet|delivery|despacho|codigo de (dto|descuento)|cupon|"
    r"ingresando (los|el|tu)|www\.|\.cl/|\.com/")
PRESENCIAL_RE = re.compile(
    r"presencial|al momento de pagar|en (el |los |la |las |sus |nuestros |nuestras )?"
    r"(local|locales|tienda|tiendas|sucursal|sucursales|restaurante|restaurant|caja|totem|boleteria)|"
    r"tiendas? fisicas?|en totem|consumo en|en el lugar")


NEGACION_RE = re.compile(
    r"(se excluyen?|excluye|no aplica|no valido|no es valido|no incluye|no considera|excepto|salvo)"
    r"\s+(?:(?:para|en|el|la|los|las|compras?|pedidos?|canal|ventas?|ni)\s+)*"
    r"(delivery|online|web|despacho|app|internet|tienda online|e-?commerce|"
    r"presencial|tiendas? fisicas?|locales?)")


def modalidad_de(texto: str) -> set[str]:
    t = NEGACION_RE.sub(" ", norm(texto))
    res = set()
    if ONLINE_RE.search(t):
        res.add("online")
    if PRESENCIAL_RE.search(t):
        res.add("presencial")
    return res


def calcular_modalidad(f: dict, cat: str, lineas: list[str]) -> list[str]:
    # 1) Extracto: es lo más explícito ("martes presencial", "todos los días online").
    m = modalidad_de(f.get("Extracto", ""))
    # 2) Bullets de la descripción que hablan del descuento / canje (no la intro del comercio).
    if not m:
        bullets = [ln for ln in lineas if len(ln) < 300 and re.search(
            r"dto|dcto|dscto|descuento|%|c[oó]digo|cup[oó]n|presencial|online|al momento de pagar|"
            r"canje|cuotas|v[aá]lido", ln, re.I)]
        m = modalidad_de(" ".join(bullets))
    # 3) Condiciones comerciales ("...al momento de pagar en compra online").
    if not m:
        cc = norm(f.get("Condiciones Comerciales", ""))
        if re.search(r"compras? (en )?(online|por internet|web)", cc):
            m.add("online")
        if re.search(r"compras? presencial|en tiendas? fisica|en (el )?local", cc):
            m.add("presencial")
    # 4) Heurísticas por categoría / campos.
    if not m:
        if "delivery" in cat:
            m = {"online"}
        elif limpiar(re.sub(r"<[^>]+>", " ", f.get("Sucursales") or "")):
            m = {"presencial"}
        elif cat.startswith("beneficios/sabores"):
            m = {"presencial"}
    if "delivery" in cat:
        m = {"online"}
    return [x for x in ("presencial", "online") if x in m]


# --------------------------------------------------------------------------- pct / título
def pct_de(*textos: str):
    for t in textos:
        if not t:
            continue
        nums = [int(x) for x in re.findall(r"(\d{1,3})\s*%", t) if 0 < int(x) <= 100]
        if nums:
            return max(nums)
    return None


def limpiar_tipo(t: str) -> str:
    t = limpiar((t or "").replace(";", " "))
    t = re.sub(r"\bdto\b\.?", "dto.", t)
    return t


# --------------------------------------------------------------------------- vigencia
MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
         "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
_FECHA_RE = re.compile(
    r"((?:\d{1,2}\s*(?:,|y|al|a|-|hasta el|hasta)\s*(?:el\s+)?)*)(\d{1,2})\s+(?:de\s+)?"
    r"(" + "|".join(MESES) + r")\s*(?:de\s+|del\s+)?(\d{4})")


def _fecha(y, m, d):
    try:
        return datetime(int(y), int(m), int(d)).strftime("%Y-%m-%d")
    except ValueError:
        return None


def calcular_vigencia(f: dict, meta: dict):
    v = norm(f.get("Vigencia", ""))
    fechas = []
    for previos, dia, mes, anio in _FECHA_RE.findall(v):
        for d in re.findall(r"\d{1,2}", previos) + [dia]:
            x = _fecha(anio, MESES[mes], d)
            if x:
                fechas.append(x)
    # "del 1 de diciembre al 31 de enero de 2027": fecha inicial sin año
    m = re.search(r"(?:del|desde el)\s+(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")\s+(?:al|hasta)", v)
    if m and fechas:
        anio = int(fechas[-1][:4])
        mes = MESES[m.group(2)]
        if mes > int(fechas[-1][5:7]):
            anio -= 1
        x = _fecha(anio, mes, m.group(1))
        if x:
            fechas.append(x)
    fechas = sorted(set(fechas))
    desde = hasta = None
    if fechas:
        hasta = fechas[-1]
        if len(fechas) > 1 or re.search(r"\b(del|desde)\b", v):
            desde = fechas[0] if len(fechas) > 1 else None
    if not hasta and meta.get("unpublish_at"):
        hasta = meta["unpublish_at"][:10]
    return desde, hasta


# --------------------------------------------------------------------------- tarjetas
CREDITO = {"visa-credito-infinite", "visa-credito-signature", "visa-credito-platinum",
           "visa-credito-gold", "visa-fan-credito", "mastercard-credito-black",
           "mastercard-credito-platinum", "mastercard-credito-dorada"}
DEBITO = {"visa-debito-infinite", "visa-debito-signature", "visa-debito-bch", "visa-cuenta-fan"}
NOMBRE_TARJETA = {
    "visa-credito-infinite": "Visa Infinite crédito", "visa-credito-signature": "Visa Signature crédito",
    "visa-credito-platinum": "Visa Platinum crédito", "visa-credito-gold": "Visa Gold crédito",
    "visa-fan-credito": "Visa FAN crédito", "mastercard-credito-black": "Mastercard Black",
    "mastercard-credito-platinum": "Mastercard Platinum", "mastercard-credito-dorada": "Mastercard Dorada",
    "visa-debito-infinite": "Visa Infinite débito", "visa-debito-signature": "Visa Signature débito",
    "visa-debito-bch": "Visa débito", "visa-cuenta-fan": "Cuenta FAN (Visa débito)",
}


def calcular_medio(f: dict, cat: str, tags: list[str], extracto: str) -> str:
    tj = set(f.get("Tarjetas Permitidas") or []) - {"All"}
    suf = " Banco de Chile / Edwards"
    if not tj or tj >= CREDITO | DEBITO:
        base = "Tarjetas de crédito y débito" + suf
    else:
        cred, deb = tj & CREDITO, tj & DEBITO
        mc = {x for x in tj if x.startswith("mastercard")}
        if len(tj) <= 4:
            base = ", ".join(NOMBRE_TARJETA.get(x, x) for x in sorted(tj)) + suf
        elif not mc and cred and deb:
            base = "Tarjetas Visa crédito y débito" + suf
        elif cred and not deb:
            base = ("Tarjetas de crédito" if mc else "Tarjetas de crédito Visa") + suf
        else:
            faltan = (CREDITO | DEBITO) - tj
            base = ("Tarjetas de crédito y débito" + suf + " (excepto "
                    + ", ".join(NOMBRE_TARJETA.get(x, x) for x in sorted(faltan)) + ")")
    if "cuotas-sin-interes" in tags or "cuotas sin inter" in norm(extracto):
        base = "Tarjetas de crédito" + suf + " (cuotas sin interés)"
    if "dolares-premio" in cat or "canje-dolares-premios" in tags:
        base = "Canje de Dólares-Premio con Tarjetas de crédito" + suf
    if "segmentado" in tags:
        base += " — solo clientes seleccionados"
    return base


# --------------------------------------------------------------------------- categorías
SUBCAT_NOMBRE = {
    "restaurantes-y-bares": "Restaurantes y bares", "40-de-descuento-visa": "40% dcto. Visa",
    "50-de-descuento-visa-infinite": "50% dcto. Visa Infinite", "dolares-premio": "Dólares-Premio",
    "sabores-gourmet": "Sabores Gourmet", "cafeterias": "Cafeterías", "comida-rapida": "Comida rápida",
    "beneficios-y-descuentos": "Marcas",
}
TAG_SUB = {"vestuario-y-calzado": "Vestuario y calzado", "hogar": "Hogar", "servicios": "Servicios",
           "transporte": "Transporte", "cuotas-sin-interes": "Cuotas sin interés"}

REGLAS_KW = [  # (categoria, regex) evaluadas en orden sobre nombre + keywords + titulo
    ("mascotas", r"mascota|perro|gato|veterin"),
    ("hogar", r"energia solar|paneles? solar|fotovoltaic|eficiencia energetica|energias? renovable"),
    ("tecnologia", r"tecnolog|celular|smartphone|computa|notebook|iphone|\bapple\b|samsung|xiaomi|"
                   r"audifono|fotograf|gamer|monitor|electronic|smart ?device|aufbau|pc factory"),
    ("servicios", r"telefon|planes? internet|\binternet\b|\bwom\b|entel|movistar|claro|seguro|"
                  r"abastible|\bgas\b|bodega|lavander|tintorer"),
    ("educacion", r"educaci|universidad|clases|curso|\blibro|librer|postgrado|idioma|colegio|"
                  r"bootcamp|programaci"),
    ("auto", r"\bauto|automotri|\bmotos?\b|vespa|neumatic|bencin|combustible|estacionamiento|"
             r"rent a car|lubricent|lavado de auto|taller mecan|electromovilidad"),
    ("viajes", r"viaje|maleta|hotel|vuelo|turismo|aerolinea|travel|hostal|lodge|cabana"),
    ("belleza_salud", r"salud|clinic|dental|dentista|odontol|estetic|psicolog|farmacia|optic|medic|"
                      r"kinesiol|gimnasio|\bgym\b|yoga|pilates|fitness|suplement|cosmet|belleza|"
                      r"peluquer|spa\b|masaje|depilac|piel|dermat|nutrici"),
    ("hogar", r"hogar|mueble|colchon|\bcamas?\b|decoraci|energ|solar|panel|cocina|limpieza|planta|"
              r"flores|florer|jardin|ventilaci|\baire\b|\bcasa\b|dormitorio|iluminaci|menaje|agua"),
    ("vestuario", r"ropa|vestuario|calzado|zapat|moda|vestido|accesorio|panuelo|joya|cartera|"
                  r"lentes de sol|outdoor|streetwear|cuero|botas|novias"),
    ("supermercado", r"supermercado|almacen|minimarket"),
    ("comida", r"restaurant|comida|cafe\b|cafeteria|pasteler|chocolate|helad|vino|cerveza|miel|"
               r"sushi|pizza|burger|panaderia|gourmet"),
    ("entretencion", r"entrada|concierto|cine\b|panorama|parque|juego|teatro|evento|musica|"
                     r"espectacul|regalo"),
]


def clasificar_kw(texto: str):
    t = norm(texto)
    for cat, rx in REGLAS_KW:
        if re.search(rx, t):
            return cat
    return None


def calcular_categoria(meta: dict, f: dict, tags: list[str]):
    c = meta.get("category") or ""
    partes = c.split("/")
    slug = partes[-1] if partes else ""
    sub = SUBCAT_NOMBRE.get(slug) or limpiar(meta.get("category_name") or "") or None
    tset = set(tags)
    texto_kw = " ".join([meta.get("name", ""), f.get("Titulo", ""), f.get("Keywords", "")])

    if c.startswith("beneficios/sabores") or c == "beneficios/delivery":
        cat = "comida"
    elif c in ("beneficios/bienestar/salud", "beneficios/bienestar/belleza"):
        cat = "belleza_salud"
    elif c == "beneficios/bienestar/deportes":
        t = norm(texto_kw)
        if re.search(r"ropa|vestuario|calzado|zapatill|asics|skechers", t):
            cat = "vestuario"
        elif re.search(r"gimnasio|gym|yoga|pilates|fitness|entrenamiento|club|padel|surf", t):
            cat = "belleza_salud"
        elif re.search(r"bici|bike|scooter|patin", t):
            cat = "otros"
        else:
            cat = "belleza_salud"
    elif c.startswith("beneficios/panoramas"):
        cat = "entretencion"
    elif c == "beneficios/viajes":
        cat = "viajes"
    elif c == "beneficios/mascotas":
        cat = "mascotas"
    elif c == "beneficios/catalogo-productos":
        cat = "otros"
    elif c == "beneficios/sustentable":
        cat = clasificar_kw(texto_kw) or "hogar"
        if cat in ("comida", "entretencion"):
            cat = "otros" if cat == "entretencion" else cat
    else:  # beneficios-y-descuentos (marcas) u otras
        if "vestuario-y-calzado" in tset:
            cat = "vestuario"
        elif "hogar" in tset:
            cat = "hogar"
        elif "transporte" in tset:
            cat = "auto"
        elif "servicios" in tset:
            cat = clasificar_kw(texto_kw) if clasificar_kw(texto_kw) in ("viajes", "auto", "educacion") else "servicios"
        else:
            cat = (clasificar_kw(texto_kw)
                   or clasificar_kw(" ".join(html_a_lineas(f.get("Descripcion", ""))[:1]))
                   or "otros")
        for tg, nombre in TAG_SUB.items():
            if tg in tset:
                sub = nombre
                break
    return cat, sub


# --------------------------------------------------------------------------- regiones
REGIONES = [
    ("Arica y Parinacota", r"arica"),
    ("Tarapacá", r"tarapaca|iquique"),
    ("Antofagasta", r"antofagasta|calama"),
    ("Atacama", r"atacama|copiapo"),
    ("Coquimbo", r"coquimbo|la serena|ovalle"),
    ("Valparaíso", r"valparaiso|vina del mar|concon|quilpue|villa alemana|san antonio|quillota|"
                   r"la calera|los andes|limache|olmue|puchuncavi|zapallar|renaca"),
    ("Metropolitana", r"metropolitana|santiago"),
    ("O'Higgins", r"higgins|rancagua|machali|san fernando|santa cruz|peumo|san vicente"),
    ("Maule", r"maule|talca|curico"),
    ("Ñuble", r"nuble|chillan"),
    ("Biobío", r"bio ?bio|concepcion|talcahuano|los angeles|san pedro de la paz|coronel|hualpen|canete"),
    ("La Araucanía", r"araucania|temuco|pucon"),
    ("Los Ríos", r"los rios|valdivia|la union"),
    ("Los Lagos", r"los lagos|puerto montt|puerto varas|osorno|castro"),
    ("Aysén", r"aysen|coihaique|coyhaique"),
    ("Magallanes", r"magallanes|punta arenas|natales"),
]


def region_de(texto: str):
    t = norm(texto)
    for nombre, rx in REGIONES:
        if re.search(rx, t):
            return nombre
    return None


def calcular_regiones(f: dict, tags: list[str]) -> list[str]:
    if "todo-chile" in tags:
        return []
    regs = set()
    for tg in tags:
        for x in tg.split(";"):
            if norm(x) in DIAS or "-" in x:  # días y tags de campaña ("navidad-2026")
                continue
            r = region_de(x)
            if r:
                regs.add(r)
    for li in re.findall(r"(?is)<li[^>]*>(.*?)</li>", f.get("Sucursales") or ""):
        campos = [limpiar(re.sub(r"<[^>]+>", " ", c)) for c in li.split(";")]
        if len(campos) >= 4:
            r = region_de(campos[2]) or region_de(campos[3])
            if r:
                regs.add(r)
    orden = [n for n, _ in REGIONES]
    return sorted(regs, key=orden.index)


# --------------------------------------------------------------------------- armado
def limpiar_comercio(f: dict, meta: dict) -> str:
    c = limpiar(f.get("Titulo") or meta.get("name") or "")
    c = re.sub(r"\s*(\d{2,3}\s*)?d[oó]lares[- ]premio\s*$", "", c, flags=re.I)
    c = re.sub(r"\s+\d{1,3}\s*%\s*(visa( infinite)?|online|presencial)?.*$", "", c, flags=re.I)
    return c.strip(" -–:") or limpiar(meta.get("name", ""))


def construir_titulo(f: dict, comercio: str, cat: str) -> str:
    tipo = limpiar_tipo(f.get("Tipo Beneficio", ""))
    ext = limpiar(f.get("Extracto", "")).rstrip(".")
    if "dolares-premio" in cat and not tipo:
        return f"Canje Dólares-Premio: {ext}" if ext else "Canje Dólares-Premio"
    partes = [p for p in (tipo, ext if len(ext) <= 90 else "") if p]
    if not partes:
        return comercio
    tit = " ".join(partes)
    return tit[0].upper() + tit[1:]


def construir_detalle(lineas: list[str], f: dict) -> str:
    if len(lineas) > 1:
        bullets = lineas[1:]
        txt = " · ".join(bullets)
        if len(txt) < 350:
            txt = lineas[0] + " · " + txt
    else:
        txt = " ".join(lineas)
    if not txt:
        txt = limpiar(f.get("Condiciones Comerciales", ""))
    vig = limpiar(f.get("Vigencia", ""))
    if vig and vig.lower() not in txt.lower():
        txt = txt + " · " + vig if txt else vig
    return txt[:597] + "..." if len(txt) > 600 else txt


def calcular_tope(lineas: list[str], f: dict):
    for ln in lineas + [limpiar(f.get("Condiciones Comerciales", ""))]:
        m = re.search(r"(tope[^.;·]*?\$\s?[\d.]+[^.;·]{0,40})", ln, re.I)
        if m:
            return limpiar(m.group(1)).rstrip(" ,")
        m = re.search(r"(tope[^·]{0,80})", ln, re.I)
        if m and re.search(r"\d", m.group(1)):
            return limpiar(m.group(1))[:100].rstrip(" ,.")
    return None



def calcular_locales(f: dict) -> list[dict]:
    """Sucursales: '<nombre|VACIO>; <dirección>; <región>; <comuna>; <horario>[; lat; lng]'.
    A veces la dirección viene en el 1er campo y el 2º es un complemento (Of, Local)."""
    out, vistos = [], set()
    for li in re.findall(r"(?is)<li[^>]*>(.*?)</li>", f.get("Sucursales") or ""):
        c = [limpiar(re.sub(r"<[^>]+>", " ", x)) for x in li.split(";")]
        c = [("" if x.upper() == "VACIO" else x) for x in c] + [""] * 5
        nombre, direc = c[0], c[1]
        calle = r"^(av\.?|avda\.?|avenida|calle|camino|cam\.|pasaje|psje\.?)\s|[a-záéíóúñ.]\s+\d{1,5}\b"
        complemento = r"^(local|loc\.?|bodega|of\.?|oficina|piso|depto|dpto|torre|stand|isla|módulo|modulo)\b"
        if nombre and re.search(r"\d", nombre) and (not direc or not re.search(r"\d", direc)
                                                   or (re.search(calle, nombre, re.I) and re.search(complemento, direc, re.I))):
            nombre, direc = "", nombre  # el 1er campo era la dirección (el 2º, un complemento)
        direc = re.sub(r"#\s*", "", direc).strip(" ,")
        comuna = c[3].strip(" .")
        if not direc or not comuna:
            continue
        k = (direc.lower(), comuna.lower())
        if k in vistos:
            continue
        vistos.add(k)
        loc = {"d": direc, "c": comuna}
        if nombre:
            loc["n"] = nombre[:60]
        out.append(loc)
    return out

def transformar(e: dict) -> dict:
    meta, f = e["meta"], e["fields"]
    tags = [t for t in (meta.get("tags") or [])]
    lineas = html_a_lineas(f.get("Descripcion", ""))
    cat_sitio = meta.get("category") or ""
    comercio = limpiar_comercio(f, meta)
    categoria, sub = calcular_categoria(meta, f, tags)
    desde, hasta = calcular_vigencia(f, meta)
    titulo = construir_titulo(f, comercio, cat_sitio)
    item = {
        "id": meta["slug"],
        "comercio": comercio,
        "titulo": titulo,
        "pct": pct_de(f.get("Tipo Beneficio", ""), meta.get("name", ""),
                      *[ln for ln in lineas[1:3]]),
        "detalle": construir_detalle(lineas, f),
        "categoria": categoria,
        "subcategoria": sub,
        "dias": calcular_dias(f, tags, lineas),
        "modalidad": calcular_modalidad(f, cat_sitio, lineas),
        "medio": calcular_medio(f, cat_sitio, tags, f.get("Extracto", "")),
        "tope": calcular_tope(lineas, f),
        "desde": desde,
        "hasta": hasta,
        "url": DETALLE.format(slug=meta["slug"]),
        "imagen": ((f.get("Logo") or {}).get("url") or ""),
        "regiones": calcular_regiones(f, tags),
        "locales": calcular_locales(f),
    }
    # cuotas sin interés / 2x1 no son % de descuento
    if item["pct"] is not None and re.search(r"cuotas sin inter", norm(titulo)) and "%" not in titulo:
        item["pct"] = None
    return item


def main() -> int:
    try:
        entradas = descargar()
        items = []
        for e in entradas:
            try:
                items.append(transformar(e))
            except Exception as ex:  # una ficha rara no debe botar todo
                print(f"  aviso: no se pudo procesar {e.get('meta', {}).get('slug')}: {ex!r}",
                      file=sys.stderr)
        if len(items) < len(entradas) * 0.9:
            raise RuntimeError(f"Demasiadas fichas con error ({len(items)}/{len(entradas)})")
        items.sort(key=lambda x: (x["categoria"], x["comercio"].lower(), x["id"]))
        salida = {
            "fuente": FUENTE,
            "nombre": NOMBRE,
            "actualizado": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "items": items,
        }
        SALIDA.parent.mkdir(parents=True, exist_ok=True)
        tmp = SALIDA.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(salida, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, SALIDA)
        print(f"OK: {len(items)} beneficios -> {SALIDA}")
        return 0
    except Exception as ex:
        print(f"ERROR bancochile: {ex}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
