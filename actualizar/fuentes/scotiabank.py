"""Fuente: Scotiabank Chile (Beneficios Scotia / ScotiaRewards).

El sitio publico https://www.scotiarewards.cl/scclubfront (a donde redirige
scotiabankchile.cl/beneficios) es server-side: cada pagina de categoria trae los
beneficios incrustados en el HTML como JavaScript:

  * descuentos.push(new Descuento(id, nombre, imagen, codigo, titulo, subtitulo,
        descuento(dias), descripcion, acceder, condicionesComercio, direcciones,
        terminosYCondiciones, generaCanje, tags_<id>))   + new Tag(...) por beneficio
  * const sitiosSantiago / sitiosRegiones = [ {...}, ... ]   (rutas de restaurantes)

No hay endpoint JSON publico: se descargan las paginas con requests y se parsean
esos literales (son JSON valido). Se recorren todas las paginas de los menus
"mundos" y "platosycomida" y se deduplica por id.

Uso (desde la carpeta actualizar/):  python fuentes/scotiabank.py
"""
from __future__ import annotations

import calendar
import html as htmlmod
import json
import os
import re
import sys
import tempfile
import unicodedata
from datetime import date, datetime
from urllib.parse import quote

import requests

FUENTE = "scotiabank"
NOMBRE = "Scotiabank"
BASE = "https://www.scotiarewards.cl/scclubfront"
START = BASE + "/categoria/mundos/descuentos"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TIMEOUT = 40
OUT = os.path.join("datos", f"{FUENTE}.json")

# Paginas conocidas con beneficios (ademas se descubren desde el menu).
PAGINAS_FIJAS = [
    "mundos/descuentos", "mundos/cuotassininteres", "mundos/viajes",
    "mundos/especialnavidad",
    "platosycomida/rutagourmet", "platosycomida/rutainternacional",
    "platosycomida/Rutadulce", "platosycomida/Rutarapida",
    "platosycomida/rutadevinas", "platosycomida/rutahogar",
    "platosycomida/rutajoven",
]
# Paginas del menu que no son beneficios (canjes, misiones, pruebas, landings).
EXCLUIR = re.compile(r"prueba|inscripcion|misiones|marketplace|https?:", re.I)

NOMBRES_PAGINA = {
    "rutagourmet": "Ruta Gourmet", "rutainternacional": "Ruta Internacional",
    "rutadulce": "Ruta Dulce", "rutarapida": "Ruta Rápida",
    "rutadevinas": "Ruta de Viñas", "rutahogar": "Ruta Hogar",
    "rutajoven": "Ruta Joven", "cuotassininteres": "Cuotas sin interés",
    "especialnavidad": "Especial Navidad", "viajes": "Viajes",
}

REGIONES = {
    1: "Tarapacá", 2: "Antofagasta", 3: "Atacama", 4: "Coquimbo",
    5: "Valparaíso", 6: "O'Higgins", 7: "Maule", 8: "Biobío", 9: "Araucanía",
    10: "Los Lagos", 11: "Aysén", 12: "Magallanes", 13: "Metropolitana",
    14: "Los Ríos", 15: "Arica y Parinacota", 16: "Ñuble",
}

# Tag del sitio -> categoria nuestra, en orden de prioridad.
TAG_CATEGORIA = [
    ("mascotas", "mascotas"), ("educacion", "educacion"),
    ("tecnologia", "tecnologia"), ("automotriz", "auto"),
    ("vestuario", "vestuario"), ("accesorios", "vestuario"),
    ("salud y belleza", "belleza_salud"), ("hogar", "hogar"),
    ("supermercado", "supermercado"),
    ("vino", "comida"), ("alimentos", "comida"),
    ("transporte", "auto"), ("viajes", "viajes"), ("regiones", "viajes"),
    ("entretencion", "entretencion"), ("ninos", "entretencion"),
    ("deportes", "entretencion"), ("electromovilidad", "auto"),
    ("regalos", "otros"), ("apps", "otros"), ("e-commerce", "otros"),
]
# Palabras en comercio/titulo que fuerzan categoria (cuando no hay tags o son ambiguos).
KW_CATEGORIA = [
    (r"combustible|estacionamiento|parking|bencin", "auto"),
    (r"salon(es)? vip|hotel|viaje", "viajes"),
    (r"samsung|movistar|entel|\bwom\b|claro|mac ?online", "tecnologia"),
    (r"restaurant|sushi|pizz|cafe", "comida"),
]

DIAS = {"lunes": 1, "martes": 2, "miercoles": 3, "jueves": 4, "viernes": 5,
        "sabado": 6, "domingo": 7}
DIA_RE = r"(lunes|martes|miercoles|jueves|viernes|sabados?|domingos?)"
MESES = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
     "septiembre", "octubre", "noviembre", "diciembre"], 1)}
MES_RE = r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre)"

MEDIO_CODIGO = {
    "todas": "Tarjetas de débito y crédito Scotiabank",
    "credito": "Tarjetas de crédito Scotiabank",
    "creditovisa": "Tarjetas de crédito Visa Scotiabank",
    "foco": "Tarjetas de crédito Scotiabank Signature / Infinite / Mastercard Black",
    "focovisa": "Tarjetas de crédito Visa Scotiabank Signature / Infinite",
    "sinwealth": "Tarjetas de crédito Scotiabank (excepto Wealth Management)",
    "wealth": "Tarjetas Wealth Management",
}


# ---------------------------------------------------------------- utilidades
def plano(h: str | None) -> str:
    """HTML -> texto plano."""
    h = h or ""
    h = re.sub(r"<\s*(br|/p|/li|/div|/h\d)[^>]*>", "\n", h, flags=re.I)
    h = re.sub(r"<li[^>]*>", "\n- ", h, flags=re.I)
    h = re.sub(r"<[^>]+>", " ", h)
    h = htmlmod.unescape(h).replace("\xa0", " ").replace("​", "")
    h = re.sub(r"[ \t]+", " ", h)
    h = re.sub(r" *\n[ \n]*", "\n", h)
    return h.strip()


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def corta(s: str, n: int = 600) -> str:
    s = re.sub(r"\s*\n\s*", " / ", s.strip())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def abs_url(u: str) -> str:
    if not u:
        return ""
    if u.startswith("http"):
        return u
    if not u.startswith("/scclubfront"):
        u = "/scclubfront" + (u if u.startswith("/") else "/" + u)
    return "https://www.scotiarewards.cl" + quote(u, safe="/:%")


# ---------------------------------------------------------------- extraccion
def _dia(d: str) -> int:
    return DIAS[d] if d in DIAS else DIAS[d[:-1]]


def extraer_dias(*textos: str) -> list[int]:
    """Primer texto que mencione dias de la semana. [] = todos los dias."""
    for t in textos:
        t = norm(t)
        if not t:
            continue
        if re.search(r"todos los dias|todo los dias|diario", t) and not re.search(DIA_RE, t):
            return []
        dias: set[int] = set()
        if re.search(r"fin(es)? de semana", t):
            dias |= {6, 7}
        # rangos "lunes a viernes", "de domingo a jueves"
        for a, b in re.findall(DIA_RE + r"\s+(?:a|al|hasta)\s+(?:el\s+)?" + DIA_RE, t):
            ia, ib = _dia(a), _dia(b)
            i = ia
            while True:
                dias.add(i)
                if i == ib:
                    break
                i = i % 7 + 1
        for d in re.findall(DIA_RE, t):
            dias.add(_dia(d))
        if dias:
            return [] if len(dias) == 7 else sorted(dias)
    return []


def menciona_dias(t: str) -> bool:
    t = norm(t)
    return bool(re.search(DIA_RE + r"|todos? los dias|fin(es)? de semana", t))


def extraer_pct(*textos: str):
    for t in textos:
        m = re.search(r"(\d{1,3}(?:[.,]\d+)?)\s*%", t or "")
        if m:
            v = float(m.group(1).replace(",", "."))
            if 0 < v <= 100:
                return int(v) if v.is_integer() else v
    return None


_NEG = re.compile(r"\b(no|ni)\s+(aplica|es valid[oa]|valid[oa]|acumulable|disponible)[^.;\n]*", re.I)
_ONLINE = re.compile(
    r"\bapps?\b|aplicaci[oó]n|www\.|https?://|\.(cl|com|net)\b|\bweb\b|sitio|online|on line|"
    r"e-?commerce|tienda virtual|canales virtuales|delivery|pedidos", re.I)
_PRESENCIAL = re.compile(
    r"presencial|tiendas? fisica|locales?\b|sucursal|showroom|en caja|restaurante|"
    r"\bmall\b|tiendas? oficiales|tiendas? ubicada|centro veterinario|clinicas? |"
    r"\b(av|avda)\.? |avenida |\bcalle |\blocal \d|estaciones? de servicio|metro de santiago", re.I)


def extraer_modalidad(principal: str, respaldo: str = "") -> list[str]:
    """principal: donde/como/condiciones; respaldo: legales (solo 2 primeras oraciones)."""
    t = norm(principal + "\n" + "\n".join(re.split(r"(?<=[a-z0-9)])\.\s+", norm(respaldo))[:2]))
    if re.search(r"(solo|exclusiv\w*)\s+(para\s+)?(consumo\s+|compras?\s+)?presencial", t):
        return ["presencial"]
    if re.search(r"(solo|exclusiv\w*)\s+(para\s+)?(compras?\s+)?(online|en linea|web)", t):
        return ["online"]
    t = _NEG.sub(" ", t)
    out = []
    if _PRESENCIAL.search(t):
        out.append("presencial")
    if _ONLINE.search(t):
        out.append("online")
    return out


def _fecha(d, mes, anio):
    try:
        return date(int(anio), MESES[mes.replace("setiembre", "septiembre")], int(d)).isoformat()
    except (ValueError, KeyError):
        return None


def _fin_mes(mes, anio):
    m = MESES[mes.replace("setiembre", "septiembre")]
    return date(int(anio), m, calendar.monthrange(int(anio), m)[1]).isoformat()


def extraer_vigencia(texto: str, anio_def: int):
    t = re.sub(r"\s+", " ", norm(texto))
    # solo la primera oracion que habla de la vigencia (evita fechas de exclusiones)
    frases = re.split(r"(?<=[a-z0-9)])\.\s+", t)
    t = next((f for f in frases if re.search(r"valid|vigen", f)), t)
    D = r"(\d{1,2})"
    Y = r"(?:\s+(?:de|del)\s+(\d{4}))?"
    sem = r"(?:" + DIA_RE + r"\s+)?"
    # desde el 26 de noviembre hasta (el) 7 de diciembre de 2026 / entre el X de M y el Y de M de A
    m = re.search(r"(?:desde|entre)\s+(?:el\s+)?" + sem + D + r"\s+de\s+" + MES_RE + Y +
                  r"\s+(?:hasta|al|y)\s+(?:el\s+)?" + sem + D + r"\s+de\s+" + MES_RE + Y, t)
    if m:
        d1, m1, y1, d2, m2, y2 = m.group(2), m.group(3), m.group(4), m.group(6), m.group(7), m.group(8)
        y2 = y2 or y1 or anio_def
        y1 = y1 or (int(y2) - 1 if MESES.get(m1, 0) > MESES.get(m2, 0) else y2)
        return _fecha(d1, m1, y1), _fecha(d2, m2, y2)
    # del 7 al 13 de diciembre de 2026
    m = re.search(r"(?:del?|desde el)\s+" + D + r"\s+(?:al|hasta el)\s+" + D + r"\s+de\s+" + MES_RE + Y, t)
    if m:
        y = m.group(4) or anio_def
        return _fecha(m.group(1), m.group(3), y), _fecha(m.group(2), m.group(3), y)
    desde = None
    m = re.search(r"desde\s+(?:el\s+)?" + sem + D + r"\s+de\s+" + MES_RE + Y, t)
    if m:
        desde = _fecha(m.group(2), m.group(3), m.group(4) or anio_def)
    # hasta el 31 de diciembre de 2026
    m = re.search(r"hasta\s+(?:el\s+)?" + sem + D + r"\s+de\s+" + MES_RE + Y, t)
    if m:
        return desde, _fecha(m.group(2), m.group(3), m.group(4) or anio_def)
    # hasta diciembre (de) 2026
    m = re.search(r"hasta\s+(?:el\s+mes\s+de\s+)?" + MES_RE + r"(?:\s+(?:de\s+)?(\d{4}))?", t)
    if m:
        return desde, _fin_mes(m.group(1), m.group(2) or anio_def)
    # todos los jueves de diciembre de 2026 / durante diciembre 2026 / dias de diciembre de 2026
    m = re.search(r"(?:de|durante(?: el mes de)?|mes de)\s+" + MES_RE + r"\s+(?:de\s+)?(\d{4})", t)
    if m and not desde:
        mes, y = m.group(1), m.group(2)
        return desde or _fecha(1, mes, y), _fin_mes(mes, y)
    return desde, None


def extraer_tope(texto: str) -> str:
    t = re.sub(r"\s+", " ", texto or "")
    m = re.search(r"[Ss]in tope[^.;]{0,40}", t)
    m2 = re.search(r"[Tt]ope[^.;$]{0,60}\$\s?\d{1,3}(?:\.\d{3})*[^.;\n-]{0,50}", t)
    if m2:
        s = m2.group(0).strip(" ,")
        s = re.sub(r"\s*,?\s*(?:en|para|v[aá]lido|pagando|ubicado)\b.*$", "", s) if len(s) > 70 else s
        return s[0].upper() + s[1:]
    if m:
        return "Sin tope de descuento"
    return ""


_MEDIO_RE = re.compile(
    r"(?:[Pp]agando|[Pp]ago|[Vv][aá]lido|[Aa]plica|exclusiv[oa]|compras)[^.;]{0,60}?\bcon\s+"
    r"(?:el total[^,]{0,40}?con\s+)?(?:tus\s+|sus\s+|su\s+|tu\s+|las\s+)?"
    r"(Tarjetas?\s+[^.;]{3,200})")


def extraer_medio(texto: str, codigo: str) -> str:
    m = _MEDIO_RE.search(re.sub(r"\s+", " ", texto or ""))
    if m:
        s = m.group(1)
        s = re.split(r"\s+(?:a trav[eé]s|e ingres|ingresando|en |para |sobre |de forma|al momento|"
                     r"seleccionad[ao]s|que cuenten|y mostrando|anunciando|informando|realizando|mediante|lo que)",
                     s)[0]
        s = s.strip(" ,")
        if 8 <= len(s) <= 220:
            return s[0].upper() + s[1:]
    return MEDIO_CODIGO.get((codigo or "").strip().lower(), "Tarjetas Scotiabank")


def categorizar(tags: list[str], *textos: str) -> str:
    blob = norm(" ".join(textos))
    for pat, cat in KW_CATEGORIA[:1]:  # combustible/estacionamiento manda
        if re.search(pat, blob):
            return cat
    ntags = [norm(x) for x in tags]
    for clave, cat in TAG_CATEGORIA:
        if any(clave in x for x in ntags):
            if cat != "otros":
                return cat
    for pat, cat in KW_CATEGORIA[1:]:
        if re.search(pat, blob):
            return cat
    return "otros"


# ---------------------------------------------------------------- descarga
def get(sess: requests.Session, url: str) -> str:
    r = sess.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    if "/error/" in r.url:
        raise requests.HTTPError(f"redirigido a {r.url}")
    r.encoding = "utf-8"
    return r.text


STR = r'"(?:[^"\\]|\\.)*"'


def parse_descuentos(s: str):
    tags: dict[str, list[str]] = {}
    for m in re.finditer(r"var tag_(\d+)_(\d+)\s*=\s*new Tag\(\s*\d+,\s*(" + STR + ")", s):
        tags.setdefault(m.group(1), []).append(json.loads(m.group(3)).strip())
    out = []
    for m in re.finditer(r"descuentos\.push\(new Descuento\((.*?),\s*tags_(\d+)\s*\)\);", s, re.S):
        try:
            arr = json.loads("[" + m.group(1) + "]")
        except json.JSONDecodeError:
            continue
        if len(arr) < 13:
            continue
        out.append((arr, tags.get(m.group(2), [])))
    return out


def parse_sitios(s: str):
    out = []
    for m in re.finditer(r"^\s*(?:const|var|let)\s+(sitios\w*)\s*=\s*(\[.*\]);?\s*$", s, re.M):
        try:
            out.extend(json.loads(m.group(2)))
        except json.JSONDecodeError:
            continue
    return out


def item_descuento(arr, tags, pagina, anio):
    (id_, nombre, imagen, codigo, titulo, subtitulo, dias_txt, descripcion,
     acceder, condiciones, direcciones, tyc) = arr[:12]
    t_desc, t_acc, t_cond = plano(descripcion), plano(acceder), plano(condiciones)
    t_dir, t_tyc = plano(direcciones), plano(tyc)
    if t_tyc.strip().lower() == "x":
        t_tyc = ""
    if t_dir.strip().lower() == "x":
        t_dir = ""
    comercio = re.sub(r"\s+", " ", (titulo or "")).strip()
    tit = re.sub(r"\s+", " ", (subtitulo or "")).strip()
    todo = "\n".join([t_desc, t_acc, t_cond, t_dir, t_tyc])

    dias_txt = (dias_txt or "").strip()
    if menciona_dias(dias_txt):
        dias = extraer_dias(dias_txt)
    else:  # campo vacio o rango de fechas ("7 al 13 de diciembre")
        m = re.search(r"v[aá]lida\s+([^.]{0,80})", t_tyc, re.I)
        dias = extraer_dias(m.group(1) if m else "")
    desde, hasta = extraer_vigencia(t_tyc or t_desc, anio)
    if not hasta and dias_txt:
        d2, h2 = extraer_vigencia(dias_txt, anio)
        desde, hasta = desde or d2, h2
    detalle = corta("\n".join(x for x in [t_desc, t_cond] if x))
    pagina_url = f"{BASE}/categoria/{pagina}"
    return {
        "id": f"d{id_}",
        "comercio": comercio,
        "titulo": tit,
        "pct": extraer_pct(tit),
        "detalle": detalle,
        "categoria": categorizar(tags, comercio, tit),
        "subcategoria": ", ".join(x for x in tags if x.upper() != x) or NOMBRES_PAGINA.get(pagina.split("/")[-1].lower(), ""),
        "dias": dias,
        "modalidad": extraer_modalidad("\n".join([t_dir, t_acc, t_cond]), t_tyc + "\n" + t_desc),
        "medio": extraer_medio(t_cond + "\n" + t_tyc + "\n" + t_desc, codigo),
        "tope": extraer_tope(t_cond + "\n" + t_tyc + "\n" + t_desc),
        "desde": desde,
        "hasta": hasta,
        "url": f"{pagina_url}?beneficio={quote(str(nombre))}",
        "imagen": abs_url(imagen),
        "regiones": [],
    }


def item_sitio(st, pagina, anio):
    partes = (st.get("descripcion") or "").split("|")
    cab = plano(partes[0]) if partes else ""
    cuerpo = plano("|".join(partes[1:])).replace("|", "\n")
    legal = plano(partes[-1]) if len(partes) > 2 else cuerpo
    nombre = re.sub(r"\s+", " ", st.get("nombre") or "").strip()
    benef = re.sub(r"\s+", " ", st.get("telefono") or "").strip()
    esp = (st.get("especialidad") or "").strip()
    ruta = NOMBRES_PAGINA.get(pagina.split("/")[-1].lower(), "Restaurantes")
    internacional = "internacional" in pagina.lower()
    desde, hasta = extraer_vigencia(cab + "\n" + legal, anio)
    region = REGIONES.get(st.get("id_region")) if not internacional else None
    dirs = [d.strip() for d in (st.get("direccion") or "").split("|") if d.strip()]
    detalle = corta(f"{benef} {esp.lower()}. Dirección: {'; '.join(dirs)}.\n{cuerpo}")
    # Rutas de restaurantes: consumo en el local (la web del sitio es solo informativa)
    modalidad = ["presencial"]
    if re.search(r"delivery|pedidos online|retiro en tienda", norm(cuerpo)):
        modalidad.append("online")
    return {
        "id": f"s{st.get('id_sitio')}",
        "comercio": nombre,
        "titulo": f"{benef} en {ruta}" if benef else ruta,
        "pct": extraer_pct(benef),
        "detalle": detalle,
        "categoria": "comida",
        "subcategoria": ruta,
        "dias": extraer_dias(esp) if menciona_dias(esp) else extraer_dias(cuerpo),
        "modalidad": modalidad,
        "medio": extraer_medio(cuerpo, "credito"),
        "tope": extraer_tope(cuerpo),
        "desde": desde,
        "hasta": hasta,
        "url": f"{BASE}/categoria/{pagina}?beneficio={st.get('id_sitio')}",
        "imagen": abs_url(st.get("imagen") or ""),
        "regiones": [region] if region else [],
        "locales": [] if internacional else [
            {"d": d.rsplit(",", 1)[0].strip(), "c": d.rsplit(",", 1)[1].strip(" .")} for d in dirs if "," in d],
    }


def descubrir_paginas(html_inicio: str) -> list[str]:
    pags = list(PAGINAS_FIJAS)
    for p in re.findall(r'href="/scclubfront/categoria/((?:mundos|platosycomida)/[^"#?]+)"', html_inicio):
        if not EXCLUIR.search(p) and p not in pags:
            pags.append(p)
    return pags


def main() -> int:
    sess = requests.Session()
    sess.headers.update({"User-Agent": UA, "Accept-Language": "es-CL,es;q=0.9"})
    anio = date.today().year
    try:
        inicio = get(sess, START)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: no se pudo descargar {START}: {e}", file=sys.stderr)
        return 1

    items: dict[str, dict] = {}
    errores = []
    for pagina in descubrir_paginas(inicio):
        url = f"{BASE}/categoria/{pagina}"
        try:
            s = inicio if pagina == "mundos/descuentos" else get(sess, url)
        except Exception as e:  # noqa: BLE001
            errores.append(f"{pagina}: {e}")
            continue
        n0 = len(items)
        for arr, tags in parse_descuentos(s):
            try:
                it = item_descuento(arr, tags, pagina, anio)
            except Exception as e:  # noqa: BLE001
                errores.append(f"{pagina} descuento {arr[0]}: {e}")
                continue
            items.setdefault(it["id"], it)  # la primera pagina (la general) manda
        for st in parse_sitios(s):
            try:
                it = item_sitio(st, pagina, anio)
            except Exception as e:  # noqa: BLE001
                errores.append(f"{pagina} sitio {st.get('id_sitio')}: {e}")
                continue
            items.setdefault(it["id"], it)
        print(f"  {pagina}: +{len(items) - n0}")

    for e in errores:
        print("  aviso:", e, file=sys.stderr)
    if len(items) < 30:
        print(f"ERROR: solo {len(items)} beneficios; el sitio pudo cambiar. No se sobrescribe {OUT}.",
              file=sys.stderr)
        return 1

    data = {
        "fuente": FUENTE,
        "nombre": NOMBRE,
        "actualizado": datetime.now().replace(microsecond=0).isoformat(),
        "items": list(items.values()),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(OUT), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, OUT)
    print(f"OK: {len(items)} beneficios -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
