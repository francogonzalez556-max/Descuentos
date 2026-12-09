"""Genera 5 propuestas visuales (HTML estáticos) con datos reales de docs/data.json.
Salida: docs/propuestas/p1..p5.html + index.html (para verlas en el celular)."""
import json
from datetime import date, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "docs" / "propuestas"
OUT.mkdir(exist_ok=True)
d = json.loads((BASE / "docs" / "data.json").read_text(encoding="utf-8"))
hoy = date.today()
dow = hoy.isoweekday()
H = hoy.isoformat()
COL = {"bancochile": "#2a64d6", "scotiabank": "#e0262e", "falabella": "#2f9e44", "entel": "#f27420", "vtr": "#c2185b", "wom": "#7b3fe4"}
NOM = {"bancochile": "Banco de Chile", "scotiabank": "Scotiabank", "falabella": "Falabella CMR", "entel": "Entel", "vtr": "VTR", "wom": "WOM"}
EMO = {"comida": "🍽️", "vestuario": "👕", "entretencion": "🎬", "belleza_salud": "💆", "hogar": "🏠", "viajes": "✈️", "supermercado": "🛒", "tecnologia": "📱", "auto": "⛽", "otros": "✨", "servicios": "🧾", "educacion": "🎓", "mascotas": "🐾"}
CATN = {"comida": "Comida", "vestuario": "Vestuario", "entretencion": "Entretención", "belleza_salud": "Belleza y salud", "hogar": "Hogar", "viajes": "Viajes", "supermercado": "Súper", "tecnologia": "Tecnología", "auto": "Auto", "otros": "Otros", "servicios": "Servicios", "educacion": "Educación", "mascotas": "Mascotas"}
DL = ["", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def vale(i, dia):
    return i.get("tipo") != "otro" and (not i.get("hasta") or i["hasta"] >= H) and (not i.get("dias") or dia in i["dias"])


def dias_txt(x):
    if not x or len(x) == 7:
        return "Todos los días"
    if sorted(x) == [6, 7]:
        return "Fin de semana"
    return ", ".join(DL[k][:3].capitalize() for k in sorted(x))


hoyit = [i for i in d["items"] if vale(i, dow)]
por_dia = {k: sum(1 for i in d["items"] if vale(i, k)) for k in range(1, 8)}
cats = {}
for i in hoyit:
    cats[i["categoria"]] = cats.get(i["categoria"], 0) + 1

# muestra: variada en fuentes y categorías, priorizando % y logo
sel, usados = [], set()
plan = [("bancochile", "comida", 2), ("scotiabank", "comida", 2), ("falabella", "comida", 2), ("entel", "comida", 2), ("vtr", None, 1), ("wom", None, 1),
        ("bancochile", "vestuario", 1), ("bancochile", "belleza_salud", 1), ("falabella", "entretencion", 1), ("wom", "entretencion", 1), ("entel", "vestuario", 1), ("scotiabank", "hogar", 1)]
for f, c, n in plan:
    cand = sorted([i for i in hoyit if i["f"] == f and (c is None or i["categoria"] == c) and i.get("imagen") and i.get("pct") and i["comercio"] not in usados],
                  key=lambda i: (-(len(i.get("dias") or []) in (1, 2)), -i["pct"]))
    for i in cand[:n]:
        usados.add(i["comercio"])
        sel.append(i)


def corto(t):
    t = t.replace("Dcto en Restaurante: ", "").replace(" (Exclusivo presencial)", "")
    return t[:70]


items = [{
    "c": i["comercio"], "t": corto(i["titulo"]), "p": i["pct"], "f": i["f"], "fn": NOM[i["f"]], "col": COL[i["f"]],
    "img": i.get("imagen", ""), "d": dias_txt(i.get("dias")), "hoy": bool(i.get("dias")) and len(i["dias"]) < 7,
    "m": " y ".join("Online" if m == "online" else "En el local" for m in i.get("modalidad", [])) or "—",
    "cat": i["categoria"], "e": EMO.get(i["categoria"], "✨"), "cn": CATN.get(i["categoria"], "Otros"),
    "v": i.get("hasta") or "", "hasta": "/".join(reversed((i.get("hasta") or "")[5:].split("-"))),
} for i in sel]

DATA = json.dumps({
    "items": items, "total": len(hoyit), "dow": dow, "diaN": DL[dow], "fecha": f"{hoy.day} de {MES[hoy.month]}", "num": hoy.day,
    "semana": [{"k": k, "n": DL[k], "c": por_dia[k], "num": (hoy + timedelta(days=k - dow)).day} for k in range(1, 8)],
    "cats": [{"k": k, "e": EMO[k], "n": CATN[k], "c": v} for k, v in sorted(cats.items(), key=lambda x: -x[1])],
    "fuentes": [{"k": k, "n": NOM[k], "col": COL[k]} for k in COL],
}, ensure_ascii=False)

TPL = Path(__file__).resolve().parent / "plantillas"
pags = []
for f in sorted(TPL.glob("*.html")):
    src = f.read_text(encoding="utf-8")
    (OUT / f.name).write_text(src.replace("/*DATA*/", "const D = " + DATA + ";"), encoding="utf-8")
    pags.append((f.stem, src.split("<title>")[1].split("</title>")[0]))

# las variantes nuevas (v*) primero
pags.sort(key=lambda x: (not x[0].startswith("v"), x[0]))
links = "".join(f'<a href="{s}.html"><b>{s.upper()}</b><span>{t}</span></a>' for s, t in pags)
(OUT / "index.html").write_text(f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Propuestas de diseño</title><style>body{{font:16px -apple-system,system-ui,sans-serif;margin:0;padding:24px;background:#eee}}
h1{{font-size:22px}}a{{display:flex;gap:14px;align-items:center;background:#fff;border-radius:14px;padding:16px;margin:10px 0;color:#111;text-decoration:none}}
b{{font-size:24px;width:40px;height:40px;border-radius:50%;background:#111;color:#fff;display:grid;place-items:center}}</style></head>
<body><h1>Elige un diseño</h1><p>Mismos descuentos reales de hoy. V1–V3 son las versiones modernas de Vitrina; P1–P5, las primeras propuestas.</p>{links}</body></html>""", encoding="utf-8")
print(len(items), "items de muestra;", len(hoyit), "válidos hoy")
