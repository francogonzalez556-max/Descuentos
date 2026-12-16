"""Ubica en el mapa los locales de cada descuento (OpenStreetMap / Nominatim).

- Respeta el límite del servicio: 1 consulta por segundo y un tiempo máximo por ejecución
  (GEO_SEGUNDOS, por defecto 600). Lo que no alcanza queda para la próxima actualización.
- Todo lo consultado se guarda en geo_cache.json (también lo que no se encontró).
- Mientras una dirección no está ubicada, el local se muestra en el centro de su comuna
  (marcado como aproximado).
"""
import json
import math
import os
import re
import time
import unicodedata
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent
CACHE = BASE / "geo_cache.json"
URL = "https://nominatim.openstreetmap.org/search"
UA = "MisDescuentos/1.0 (app personal de descuentos)"
CHILE = (-56.5, -17.0, -76.5, -66.0)  # lat min, lat max, lng min, lng max
MAX_KM_COMUNA = 30


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip(" .,")


def clave(direc, comuna):
    return f"{norm(direc)}|{norm(comuna)}"


def limpiar_dir(d):
    d = re.sub(r"\(.*?\)", " ", d)
    d = re.sub(r"(?i)\bn[°º]\s*", "", d)
    # cortar complementos: local, oficina, piso, bodega, etc.
    d = re.split(r"(?i)[,.\s-]+\s*(local|loc\.|of\.|oficina|piso|depto|dpto|bodega|stand|isla|m[oó]dulo|torre|block|casa\s+\d)\b", d)[0]
    d = re.sub(r"(?i)\bo'?\s?higgins\b", "O'Higgins", d)
    d = re.sub(r"(?i)\b(gral|gra)\.?\s", "General ", d)
    d = re.sub(r"(?i)\bpdte\.?\s", "Presidente ", d)
    d = re.sub(r"(?i)^(av|avda)\.?\s+", "Avenida ", d)
    d = re.sub(r"(?i)\bote\.?(?=\s)", "Oriente", d)
    d = re.sub(r"(?i)\bpte\.?(?=\s)", "Poniente", d)
    return re.sub(r"\s+", " ", d).strip(" ,.-")


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


class Geo:
    def __init__(self, segundos):
        self.cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
        self.limite = time.time() + segundos
        self.ultima = 0.0
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.consultas = 0
        self.solo_calle = False
        self.cortado = False

    def queda_tiempo(self):
        return time.time() < self.limite

    def _buscar(self, **params):
        espera = self.ultima + 1.1 - time.time()
        if espera > 0:
            time.sleep(espera)
        self.ultima = time.time()
        self.consultas += 1
        try:
            r = self.s.get(URL, params={**params, "format": "jsonv2", "limit": 1, "countrycodes": "cl",
                                        "addressdetails": 1}, timeout=20)
            if r.status_code in (429, 503):  # el servicio pide bajar el ritmo: se deja para después
                self.cortado = True
                return "error"
            r.raise_for_status()
            js = r.json()
        except (requests.RequestException, ValueError):
            return "error"
        self.solo_calle = False
        if not js:
            return None
        # sin número de casa en OpenStreetMap devuelve un tramo cualquiera de la calle
        self.solo_calle = js[0].get("category") == "highway" or js[0].get("addresstype") == "road"
        lat, lng = float(js[0]["lat"]), float(js[0]["lon"])
        if not (CHILE[0] <= lat <= CHILE[1] and CHILE[2] <= lng <= CHILE[3]):
            return None
        return [round(lat, 5), round(lng, 5)]

    def comuna(self, comuna):
        k = "|" + norm(comuna)
        if k not in self.cache and self.queda_tiempo() and not self.cortado:
            res = self._buscar(city=comuna, country="Chile")
            if res is None:
                res = self._buscar(q=f"{comuna}, Chile")
            if res != "error":
                self.cache[k] = res
        return self.cache.get(k)

    def direccion(self, direc, comuna, nombre=None):
        k = clave(direc, comuna)
        if k not in self.cache and self.queda_tiempo() and not self.cortado:
            calle = limpiar_dir(direc)
            res = self._buscar(street=calle, city=comuna, country="Chile") if re.search(r"\d", calle) else None
            if res and res != "error" and self.solo_calle and nombre:
                # la calle sola es imprecisa: probar con el nombre del local, si cae cerca
                por_nombre = self._buscar(q=f"{nombre}, {comuna}, Chile")
                if por_nombre and por_nombre != "error" and not self.solo_calle and km(por_nombre, res) < 8:
                    res = por_nombre
            if res is None:
                res = self._buscar(q=f"{calle}, {comuna}, Chile")
            sin_av = re.sub(r"(?i)^(av\.?|avda\.?|avenida)\s+", "", calle)
            if res is None and sin_av != calle:
                res = self._buscar(street=sin_av, city=comuna, country="Chile")
            if res == "error":
                return None
            centro = self.comuna(comuna)
            if res and centro and km(res, centro) > MAX_KM_COMUNA:
                res = None  # encontró otro lugar con el mismo nombre
            self.cache[k] = res
        return self.cache.get(k)

    def guardar(self):
        CACHE.write_text(json.dumps(self.cache, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


def ubicar(items):
    """Agrega 'll' (y 'a': 1 si es aproximado) a cada local. Devuelve un resumen."""
    seg = float(os.environ.get("GEO_SEGUNDOS", "600"))
    g = Geo(seg)
    # los que ya traen coordenadas (malls conocidos) no se geocodifican
    locales = [l for i in items for l in i.get("locales") or [] if not l.get("ll")]
    # primero las comunas (sirven de respaldo para todo), luego las direcciones más repetidas
    for c in sorted({l["c"] for l in locales}):
        g.comuna(c)
    cuenta = {}
    for l in locales:
        k = clave(l["d"], l["c"])
        cuenta[k] = cuenta.get(k, 0) + 1
    pend = sorted({clave(l["d"], l["c"]): l for l in locales if clave(l["d"], l["c"]) not in g.cache}.values(),
                  key=lambda l: -cuenta[clave(l["d"], l["c"])])
    for l in pend:
        if not g.queda_tiempo() or g.cortado:
            break
        g.direccion(l["d"], l["c"], l.get("n"))
    g.guardar()

    exactos = aprox = sin = 0
    for i in items:
        for l in i.get("locales") or []:
            if l.get("ll"):
                exactos += 1  # coordenadas fijas de la fuente
                continue
            ll = g.cache.get(clave(l["d"], l["c"]))
            if ll:
                l["ll"] = ll
                exactos += 1
            elif g.cache.get("|" + norm(l["c"])):
                l["ll"] = g.cache["|" + norm(l["c"])]
                l["a"] = 1
                aprox += 1
            else:
                sin += 1
        if i.get("locales"):
            i["locales"] = [l for l in i["locales"] if l.get("ll")]
    faltan = sum(1 for k in {clave(l["d"], l["c"]) for l in locales} if k not in g.cache)
    return f"locales en el mapa: {exactos} exactos, {aprox} aproximados (por comuna), {sin} sin ubicar · " \
           f"{g.consultas} consultas · faltan {faltan} direcciones por ubicar"
