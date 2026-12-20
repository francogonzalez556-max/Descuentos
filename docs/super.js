'use strict';
/* Pestaña Súper: cotizar el carro en varios supermercados y repartir la compra. */

const TIENDAS = {
  jumbo: { n: 'Jumbo', c: '#2b9a3e', auto: true },
  santaisabel: { n: 'Santa Isabel', c: '#e2231a', auto: true },
  tottus: { n: 'Tottus', c: '#6ca51f', auto: true },
  lider: { n: 'Líder', c: '#0071ce', auto: false, buscar: q => `https://www.lider.cl/search?q=${encodeURIComponent(q)}` },
  unimarc: { n: 'Unimarc', c: '#da291c', auto: false, buscar: q => `https://www.unimarc.cl/search?q=${encodeURIComponent(q)}` },
  alvi: { n: 'Alvi', c: '#f39200', auto: false, buscar: q => `https://www.alvi.cl/search?q=${encodeURIComponent(q)}` },
};
// Orden aproximado de los pasillos (primero el que coincide)
const PASILLOS = [
  ['Frutas y verduras', /frutas|verdura|hortaliza|ensalada|palta|tomate|papa|cebolla|platano|manzana|limon|lechuga/],
  ['Panadería', /panaderia|pasteleria|\bpan\b|hallulla|marraqueta|tortilla|queque/],
  ['Carnes, pollo y pescados', /carniceria|carne|vacuno|cerdo|pollo|pavo|cordero|pescad|marisco|salmon|molida|longaniza|chorizo/],
  ['Fiambres y quesos', /fiambre|jamon|salame|queso|vienesa|mortadela|paté|pate\b/],
  ['Lácteos y huevos', /lacteo|leche|yogur|mantequilla|margarina|crema|postre|huevo|manjar/],
  ['Congelados', /congelad|helado|hielo|papas fritas/],
  ['Despensa (arroz, fideos, salsas)', /arroz|fideo|pasta|legumbre|poroto|lenteja|garbanzo|salsa|ketchup|mayonesa|mostaza|aderezo|aceite|vinagre|conserva|atun|jurel|condimento|especia|sal\b|harina|sopa|caldo|pure/],
  ['Desayuno y dulces', /desayuno|cafe|\bte\b|infusion|cereal|avena|mermelada|azucar|endulzante|miel|cacao|chocolate|galleta|dulce|confite|golosina/],
  ['Snacks', /snack|papas|ramitas|mani|frutos secos|cabritas|nachos/],
  ['Bebidas y jugos', /bebida|gaseosa|jugo|agua|nectar|energetica|isotonica/],
  ['Vinos, cervezas y licores', /vino|cerveza|licor|pisco|ron\b|whisky|vodka|espumante|gin\b/],
  ['Limpieza y hogar', /limpieza|detergente|lavaloza|cloro|desinfectante|suavizante|papel higienico|toalla de papel|servilleta|bolsa|esponja|limpiador|lavado|aseo|insecticida/],
  ['Cuidado personal', /perfumeria|cuidado personal|shampoo|acondicionador|jabon|desodorante|pasta dental|cepillo|afeitar|toalla higienica|protector|crema corporal/],
  ['Bebés', /bebe|pañal|panal|toallita humeda/],
  ['Mascotas', /mascota|perro|gato|alimento para/],
];
const STOP = new Set(['de', 'del', 'la', 'el', 'los', 'las', 'en', 'con', 'para', 'y', 'x', 'un', 'una', 'al']);
const UNIDAD = /(\d+(?:[.,]\d+)?)\s*(kg|kilo|kilos|g|gr|grs|gramos|l|lt|lts|litro|litros|ml|cc|un|und|unid|unidades)\b/;

const SU = Object.assign({
  tiendas: Object.keys(TIENDAS), tarjetas: [], carro: [], k: 2, dia: 'hoy', paso: 0,
}, JSON.parse(localStorage.getItem('desc_super') || '{}'));
const guardarSU = () => { const { dia, ...r } = SU; localStorage.setItem('desc_super', JSON.stringify(r)); };

let CAT = null, CARGANDO = null, REGLAS = { reglas: [], tarjetas: [] }, CAT_INFO = {};
const fm = m => m && m === m.toUpperCase() ? m.toLowerCase().replace(/(^|[\s-])\S/g, c => c.toUpperCase()) : (m || '');
const peso = n => '$' + Math.round(n).toLocaleString('es-CL');

// ---------- catálogo ----------
function tamDe(txt) {
  const t = norm(txt).replace(/(\d),(\d)/g, '$1.$2');
  const m = t.match(UNIDAD);
  if (!m) return null;
  let v = parseFloat(m[1]); const u0 = m[2];
  let u = 'un';
  if (/^k/.test(u0)) { v *= 1000; u = 'g'; } else if (/^g/.test(u0)) u = 'g';
  else if (/^(l|lt|lts|litro|litros)$/.test(u0)) { v *= 1000; u = 'ml'; } else if (/^(ml|cc)$/.test(u0)) u = 'ml';
  const pack = t.match(/(\d+)\s*x\s*\d/); // "6 x 350 ml"
  if (pack && u !== 'un') v *= +pack[1];
  return v > 0 ? { v, u } : null;
}
const tamTxt = t => !t ? '' : t.u === 'g' ? (t.v >= 1000 ? `${+(t.v / 1000).toFixed(2)} kg` : `${t.v} g`) : t.u === 'ml' ? (t.v >= 1000 ? `${+(t.v / 1000).toFixed(2)} L` : `${t.v} ml`) : `${t.v} un`;
const tokens = s => norm(s).replace(/[^a-z0-9ñ ]/g, ' ').split(/\s+/).filter(w => w && !STOP.has(w));

function cargarCatalogo() {
  if (CAT) return Promise.resolve(CAT);
  if (CARGANDO) return CARGANDO;
  const auto = Object.keys(TIENDAS).filter(t => TIENDAS[t].auto);
  CARGANDO = Promise.all([
    fetch('super/reglas.json', { cache: 'no-cache' }).then(r => r.json()).then(j => { REGLAS = j; }).catch(() => {}),
    ...auto.map(t => fetch(`super/${t}.json`, { cache: 'no-cache' }).then(r => r.ok ? r.json() : null).catch(() => null).then(j => {
      if (!j) return [];
      CAT_INFO[t] = { actualizado: j.actualizado, total: j.productos.length };
      return j.productos.map(([id, n, m, p, nl, tj, u, cat, e, img, promo]) => ({
        t, id: String(id), n, m: m || '', p, nl, tj, u, cat: cat || '', e, img: img ? (j.img || '') + img : '', promo,
        _t: ' ' + tokens(`${n} ${m}`).join(' ') + ' ', _m: tokens(m || '').join(' '), _c: norm(`${cat} ${n}`), tam: tamDe(n),
      }));
    })),
  ]).then(res => { CAT = res.slice(1).flat(); CAT_POR = {}; CAT.forEach(p => { CAT_POR[p.t + ':' + p.id] = p; }); return CAT; });
  return CARGANDO;
}
let CAT_POR = {};

// productos que contienen todas las palabras (permite 1 faltante si la búsqueda es larga)
function buscarProd(q, tienda) {
  const ws = tokens(q);
  if (!ws.length) return [];
  const minimo = ws.length >= 4 ? ws.length - 1 : ws.length;
  const pares = ws.map((w, i) => /^\d+$/.test(w) && i > 0 && !/^\d/.test(ws[i - 1]) ? ` ${ws[i - 1]} ${w} ` : null).filter(Boolean);
  return CAT.filter(p => (!tienda || p.t === tienda) && ws.reduce((s, w) => s + (p._t.includes(' ' + w) ? 1 : 0), 0) >= minimo
    && pares.every(x => p._t.includes(x)));
}
const marcaEn = (q, prods) => { // marca mencionada en el texto
  const ws = tokens(q);
  const marcas = [...new Set(prods.map(p => p._m).filter(Boolean))];
  return marcas.find(m => m.split(' ').every(x => ws.includes(x))) || '';
};

// ---------- reglas de descuento ----------
const diaCompra = () => SU.dia === 'hoy' ? DOW_HOY : SU.dia;
function fechaCompra() {
  const d = new Date(hoyD); const delta = (diaCompra() - DOW_HOY + 7) % 7; d.setDate(d.getDate() + delta); return iso(d);
}
function reglasDe(tienda) {
  const f = fechaCompra(), d = diaCompra();
  return REGLAS.reglas.filter(r => r.super === tienda && SU.tarjetas.includes(r.tarjeta) && (!r.hasta || r.hasta >= f)
    && (r.fechas ? r.fechas.some(x => { const [a, b] = x.split('/'); return f >= a && f <= b; }) : r.dias.includes(d)));
}
const aplica = (r, p) => Array.isArray(r.alcance) && r.alcance.some(a => p._c.includes(norm(a))) && !(r.excluye || []).some(x => p._c.includes(norm(x)));

// precio unitario efectivo de un producto (tarjeta del súper y % por categoría del día)
function precioEf(p, tienda) {
  let best = p.p, nota = '';
  const tarj = tienda === 'tottus' ? ['cmr', 'precio CMR'] : ['cencosud', 'precio Tarjeta Cencosud'];
  if (p.tj && p.tj < best && TIENDAS[tienda].auto && SU.tarjetas.includes(tarj[0])) { best = p.tj; nota = tarj[1]; }
  for (const r of reglasDe(tienda)) {
    if (r.devolucion || r.alcance === 'total' || !aplica(r, p)) continue;
    const v = p.p * (1 - r.pct / 100);
    if (v < best) { best = v; nota = `${r.pct}% ${DIAS_L[diaCompra()]}`; }
  }
  return { v: best, nota };
}

// ---------- carro ----------
const nuevoId = () => Math.random().toString(36).slice(2, 9);

function itemDesdeProducto(p) {
  const marca = p._m;
  const q = tokens(norm(p.n).replace(/(\d),(\d)/g, '$1.$2').replace(UNIDAD, ' ').replace(/\d+\s*x\s*/g, ' ')).filter(w => !marca.split(' ').includes(w)).join(' ');
  return { id: nuevoId(), q, marca, tam: p.tam, n: p.n, cant: 1, fijo: { [p.t]: p.id }, manual: {} };
}

// candidatos de un ítem en una tienda, más barato primero
function candidatos(it, tienda) {
  if (it.pend) return [];
  let arr = buscarProd(tokens(it.q).length ? it.q : it.marca, tienda);
  if (it.marca) arr = arr.filter(p => p._m === it.marca || p._m.includes(it.marca) || p._t.includes(' ' + it.marca));
  if (it.tam) arr = arr.filter(p => p.tam && p.tam.u === it.tam.u && Math.abs(p.tam.v - it.tam.v) <= it.tam.v * 0.12);
  return arr.map(p => ({ p, ...precioEf(p, tienda) })).sort((a, b) => a.v - b.v);
}

// precio del ítem en cada tienda: { tienda: {v, p?, nota, manual?} }
function preciosItem(it) {
  const out = {};
  for (const t of SU.tiendas) {
    if (TIENDAS[t].auto) {
      if (!CAT) continue;
      const fijo = it.fijo && it.fijo[t] && CAT_POR[t + ':' + it.fijo[t]];
      const c = fijo ? { p: fijo, ...precioEf(fijo, t) } : candidatos(it, t)[0];
      if (c) out[t] = c;
    } else if (it.manual && it.manual[t]) {
      out[t] = { v: it.manual[t], manual: true, nota: 'precio anotado' };
    }
  }
  return out;
}

// ---------- reparto óptimo ----------
function totalTienda(t, lineas) { // aplica % a toda la boleta (con tope)
  const bruto = lineas.reduce((s, l) => s + l.sub, 0);
  let desc = 0, notas = [];
  for (const r of reglasDe(t)) {
    if (r.alcance !== 'total' || r.devolucion) continue;
    const base = lineas.filter(l => !l.p || !(r.excluye || []).some(x => l.p._c.includes(norm(x)))).reduce((s, l) => s + l.sub, 0);
    let d = base * r.pct / 100; if (r.tope) d = Math.min(d, r.tope);
    if (d > desc) { desc = d; notas = [r.texto]; }
  }
  const devol = reglasDe(t).filter(r => r.devolucion).map(r => ({ v: bruto * r.pct / 100, texto: r.texto }));
  return { bruto, desc, total: bruto - desc, notas, devol };
}

function combinaciones(arr, k) {
  const out = [];
  const rec = (i, acc) => { if (acc.length === k) return out.push([...acc]); for (let j = i; j < arr.length; j++) { acc.push(arr[j]); rec(j + 1, acc); acc.pop(); } };
  rec(0, []); return out;
}

function planes() {
  const items = SU.carro.filter(i => !i.pend);
  const precios = items.map(preciosItem);
  const tiendas = SU.tiendas.filter(t => precios.some(pr => pr[t]));
  const pctTotal = t => Math.max(0, ...reglasDe(t).filter(r => r.alcance === 'total' && !r.devolucion).map(r => r.pct));
  const res = [];
  for (let k = 1; k <= tiendas.length; k++) {
    let mejor = null;
    for (const sub of combinaciones(tiendas, k)) {
      const por = Object.fromEntries(sub.map(t => [t, []])); const faltan = [];
      items.forEach((it, i) => {
        let bt = null, bv = Infinity;
        for (const t of sub) { const pr = precios[i][t]; if (pr && pr.v * (1 - pctTotal(t) / 100) < bv) { bv = pr.v * (1 - pctTotal(t) / 100); bt = t; } }
        if (bt) por[bt].push({ it, ...precios[i][bt], sub: precios[i][bt].v * it.cant }); else faltan.push(it);
      });
      if (sub.some(t => !por[t].length)) continue; // una tienda sin productos no suma
      const tot = Object.fromEntries(sub.map(t => [t, totalTienda(t, por[t])]));
      const total = Object.values(tot).reduce((s, x) => s + x.total, 0);
      const cand = { k, sub, por, tot, total, faltan };
      if (!mejor || faltan.length < mejor.faltan.length || (faltan.length === mejor.faltan.length && total < mejor.total)) mejor = cand;
    }
    if (mejor) res.push(mejor);
  }
  return res;
}

const pasilloDe = l => { const t = l.p ? l.p._c : norm(l.it.n + ' ' + l.it.q); const i = PASILLOS.findIndex(([, re]) => re.test(t)); return i < 0 ? 99 : i; };

// ---------- vista ----------
window.renderSuper = async () => {
  const v = $('#vistaSuper');
  if (!CAT) {
    v.innerHTML = '<p class="vacio">Cargando precios de los supermercados…</p>';
    await cargarCatalogo();
    if (S.vista !== 'super') return;
  }
  const d = diaCompra();
  const dias = [['hoy', `Hoy · ${DIAS[DOW_HOY]}`], ...[1, 2, 3, 4, 5, 6, 7].filter(x => x !== DOW_HOY).map(x => [x, DIAS[x]])];
  const pend = SU.carro.filter(i => i.pend);
  const ps = SU.carro.length ? planes() : [];
  if (ps.length && !ps.some(p => p.k === SU.k)) SU.k = ps[Math.min(1, ps.length - 1)].k;
  const plan = ps.find(p => p.k === SU.k);
  const fechaDatos = Object.values(CAT_INFO).map(x => x.actualizado).filter(Boolean).sort()[0];

  v.innerHTML = `
  <div class="suBusca v"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
    <input id="suQ" type="search" placeholder="Agregar: leche colun, arroz, detergente…" autocomplete="off" enterkeyhint="search"></div>
  <div id="suRes"></div>
  <div class="suAcc">
    <button class="chip" data-su="pegar">Pegar lista</button>
    <button class="chip" data-su="config">Súper y tarjetas</button>
    ${SU.carro.length ? '<button class="chip" data-su="enviar">Enviar</button><button class="chip" data-su="vaciar">Vaciar</button>' : ''}
  </div>
  <h2 class="suT">Compro el</h2>
  <div class="fila suDias">${dias.map(([x, t]) => `<button class="chip ${String(SU.dia) === String(x) ? 'on' : ''}" data-sudia="${x}">${t}</button>`).join('')}</div>
  ${descuentosDelDia(d)}
  ${pend.length ? `<button class="suPend v" data-su="pend">${pend.length} producto${pend.length > 1 ? 's' : ''} por definir: elige marca o tamaño ›</button>` : ''}
  <h2 class="suT">Mi carro <small>${SU.carro.length ? SU.carro.reduce((s, i) => s + i.cant, 0) + ' productos' : ''}</small></h2>
  ${SU.carro.length ? `<div class="suCarro">${SU.carro.map(filaCarro).join('')}</div>`
    : '<p class="vacio" style="padding:14px 0">Agrega productos con el buscador o pega una lista.</p>'}
  ${ps.length ? `<h2 class="suT">¿En cuántos supermercados?</h2>
    <div class="suKs">${ps.map((p, i) => `<button class="v ${p.k === SU.k ? 'on' : ''}" data-suk="${p.k}">
      <b>${p.k} súper</b><span>${peso(p.total)}</span><small>${i ? (ps[i - 1].total - p.total > 0 ? 'ahorras ' + peso(ps[i - 1].total - p.total) : 'sin ahorro') : p.sub.map(t => TIENDAS[t].n).join('')}${p.faltan.length ? ` · faltan ${p.faltan.length}` : ''}</small></button>`).join('')}</div>
    ${ps.length === 1 && SU.tiendas.filter(t => TIENDAS[t].auto).length > 1 ? `<p class="nota" style="margin:8px 0 0">Todo sale más barato en ${TIENDAS[ps[0].sub[0]].n}: repartir en más supermercados no ahorra.</p>` : ''}
    ${plan ? planHTML(plan) : ''}` : ''}
  <p class="nota" style="margin:16px 0 0">Precios online${fechaDatos ? ' del ' + new Date(fechaDatos).toLocaleDateString('es-CL', { day: 'numeric', month: 'short' }) : ''} de Jumbo, Santa Isabel y Tottus; pueden variar en tienda.
    Líder, Unimarc y Alvi no permiten leer sus precios: anótalos en cada producto si quieres compararlos.</p>`;
  const q = $('#suQ');
  q.addEventListener('input', () => { clearTimeout(window._suT); window._suT = setTimeout(() => resultados(q.value), 200); });
};

function descuentosDelDia(d) {
  const f = fechaCompra();
  const todas = REGLAS.reglas.filter(r => SU.tiendas.includes(r.super) && (!r.hasta || r.hasta >= f)
    && (r.fechas ? r.fechas.some(x => { const [a, b] = x.split('/'); return f >= a && f <= b; }) : r.dias.includes(d)));
  if (!todas.length) return '<p class="nota" style="margin:6px 0 0">Sin descuentos de supermercado este día.</p>';
  return `<div class="suDesc">${todas.map(r => {
    const on = SU.tarjetas.includes(r.tarjeta);
    return `<div class="${on ? 'on' : ''}"><i style="background:${TIENDAS[r.super].c}"></i><span><b>${TIENDAS[r.super].n}</b> ${esc(r.texto)}
      ${on ? '' : `<small>No lo cuento: activa “${esc((REGLAS.tarjetas.find(x => x[0] === r.tarjeta) || [, r.tarjeta])[1])}” en Súper y tarjetas</small>`}</span></div>`;
  }).join('')}</div>`;
}

function filaCarro(it) {
  const pr = it.pend ? {} : preciosItem(it);
  const vs = Object.values(pr).map(x => x.v);
  const rango = vs.length ? (Math.min(...vs) === Math.max(...vs) ? peso(Math.min(...vs)) : `${peso(Math.min(...vs))} – ${peso(Math.max(...vs))}`) : '';
  return `<div class="suIt v ${it.pend ? 'pend' : ''}">
    <button class="x" data-suit="${it.id}"><b>${esc(it.n)}</b><small>${it.pend ? 'Toca para elegir marca o tamaño' : vs.length ? `${rango} · en ${vs.length} súper` : 'No encontrado: toca para ver opciones'}</small></button>
    <span class="cant"><button data-sucant="${it.id}" data-d="-1" aria-label="Menos">−</button><b>${it.cant}</b><button data-sucant="${it.id}" data-d="1" aria-label="Más">+</button></span></div>`;
}

function planHTML(plan) {
  let h = '';
  for (const t of plan.sub) {
    const tot = plan.tot[t];
    const lineas = [...plan.por[t]].sort((a, b) => pasilloDe(a) - pasilloDe(b));
    let pas = -1;
    h += `<section class="suPlan v" style="--c:${TIENDAS[t].c}"><h3><i></i>${TIENDAS[t].n}<span>${peso(tot.total)}</span></h3>
      ${tot.desc ? `<p class="suNota">Incluye −${peso(tot.desc)}: ${esc(tot.notas.join(', '))}</p>` : ''}
      ${tot.devol.map(x => `<p class="suNota">Además te devuelven ~${peso(x.v)}: ${esc(x.texto)}</p>`).join('')}
      ${lineas.map(l => {
        const pi = pasilloDe(l); const cab = pi !== pas ? `<h4>${pi === 99 ? 'Otros' : PASILLOS[pi][0]}</h4>` : ''; pas = pi;
        const oferta = l.p && l.p.nl ? `<span class="of">Oferta</span><s>${peso(l.p.nl)}</s>` : '';
        const extra = [l.nota, l.p && l.p.promo].filter(Boolean).map(x => `<span class="of2">${esc(x)}</span>`).join('');
        return `${cab}<button class="suL" data-suit="${l.it.id}"><span class="q">${l.it.cant}×</span>
          <span class="x"><b>${esc(l.p ? l.p.n : l.it.n)}</b><small>${l.p && l.p.m ? esc(fm(l.p.m)) + ' · ' : ''}${peso(l.v)} c/u ${oferta}${extra}</small></span><span class="s">${peso(l.sub)}</span></button>`;
      }).join('')}</section>`;
  }
  if (plan.faltan.length) h += `<p class="nota" style="margin:10px 0 0">No encontrados en estos súper: ${plan.faltan.map(i => esc(i.n)).join(', ')}.</p>`;
  return h;
}

// resultados del buscador: productos agrupados (mismo producto en varias tiendas)
function resultados(q) {
  const caja = $('#suRes');
  if (!caja) return;
  if (tokens(q).length === 0) { caja.innerHTML = ''; return; }
  const arr = buscarProd(q).filter(p => SU.tiendas.includes(p.t));
  const grupos = new Map();
  for (const p of arr) {
    const k = p.e || `${p._m}|${tokens(p.n).filter(w => !/^\d/.test(w)).join(' ')}|${tamTxt(p.tam)}`;
    const g = grupos.get(k) || { ps: [] }; g.ps.push(p); grupos.set(k, g);
  }
  const ws = tokens(q);
  const score = p => ws.filter(w => p._t.includes(' ' + w)).length / p._t.trim().split(' ').length;
  const lista = [...grupos.values()].map(g => ({ ...g, min: Math.min(...g.ps.map(p => p.p)), sc: Math.max(...g.ps.map(score)) + g.ps.length * 0.02 }))
    .sort((a, b) => b.sc - a.sc || a.min - b.min).slice(0, 40);
  const marca = marcaEn(q, arr);
  caja.innerHTML = lista.length ? `<div class="suLista v">
    <button class="suOpc libre" data-sulibre="${esc(q)}"><span class="x"><b>Agregar “${esc(q)}”</b><small>${marca ? `La más barata de ${esc(marca)} en cada súper` : 'Te muestro marcas para elegir'}</small></span></button>
    ${lista.map(g => opcionHTML(g.ps)).join('')}</div>` : `<p class="nota">Sin resultados para “${esc(q)}”.</p>`;
}

function opcionHTML(ps, attr = 'suadd') {
  const p = [...ps].sort((a, b) => a.p - b.p)[0];
  const tiendas = [...new Set(ps.map(x => x.t))].map(t => `<i style="background:${TIENDAS[t].c}" title="${TIENDAS[t].n}"></i>`).join('');
  return `<button class="suOpc" data-${attr}="${esc(p.t + ':' + p.id)}">
    ${p.img ? `<img src="${esc(p.img)}" alt="" loading="lazy" onerror="this.remove()">` : '<span class="ph"></span>'}
    <span class="x"><b>${esc(p.n)}</b><small>${esc(fm(p.m))}${p.m ? ' · ' : ''}desde ${peso(p.p)} en ${TIENDAS[p.t].n}${p.nl ? ' · <span class="of">Oferta</span>' : ''}</small></span>
    <span class="ts">${tiendas}</span></button>`;
}

// ---------- hojas ----------
function hojaItem(id) {
  const it = SU.carro.find(i => i.id === id);
  if (!it) return;
  if (it.pend) return hojaElegir(it);
  const pr = preciosItem(it);
  const filas = SU.tiendas.map(t => {
    const T = TIENDAS[t], x = pr[t];
    if (T.auto) {
      return `<div class="suTi" style="--c:${T.c}"><i></i><span class="x"><b>${T.n}</b>${x ? `<small>${esc(x.p.n)}${x.nota ? ' · ' + esc(x.nota) : ''}</small>` : '<small>No lo encontré</small>'}</span>
        <span class="s">${x ? peso(x.v) : '—'}</span><button class="mini" data-sucambiar="${it.id}|${t}">Cambiar</button></div>`;
    }
    return `<div class="suTi" style="--c:${T.c}"><i></i><span class="x"><b>${T.n}</b><small><a href="${esc(T.buscar(it.marca ? it.marca + ' ' + it.q : it.n))}" target="_blank" rel="noopener">Ver precio en ${T.n} ›</a></small></span>
      <input class="suMan" type="number" inputmode="numeric" placeholder="$ precio" value="${it.manual && it.manual[t] || ''}" data-suman="${it.id}|${t}"></div>`;
  }).join('');
  abrirHoja(`<h2 style="margin:0">${esc(it.n)}</h2>
    <p class="sub">${it.marca ? 'Marca ' + esc(it.marca) + ' · ' : 'Cualquier marca · '}${it.tam ? tamTxt(it.tam) : 'cualquier tamaño'}</p>
    <h3 class="t">Precio por supermercado</h3>${filas}
    <button class="btn" data-suelegir="${it.id}">Elegir otra marca o tamaño</button>
    <button class="btn" data-suquitar="${it.id}">Quitar del carro</button>
    <button class="btn pri" onclick="cerrarHoja()">Listo</button>`);
}

// opciones para un ítem sin marca/tamaño definidos ("leche")
function hojaElegir(it) {
  const arr = buscarProd(it.q + (it.marca ? ' ' + it.marca : '')).filter(p => SU.tiendas.includes(p.t));
  const grupos = new Map();
  for (const p of arr) { const k = p.e || `${p._m}|${tamTxt(p.tam)}|${tokens(p.n).join(' ')}`; (grupos.get(k) || grupos.set(k, []).get(k)).push(p); }
  const lista = [...grupos.values()].sort((a, b) => a[0].n.length - b[0].n.length || Math.min(...a.map(p => p.p)) - Math.min(...b.map(p => p.p))).slice(0, 50);
  // agrupado por marca
  const porMarca = new Map();
  lista.forEach(g => { const m = fm(g[0].m) || 'Sin marca'; (porMarca.get(m) || porMarca.set(m, []).get(m)).push(g); });
  abrirHoja(`<h2 style="margin:0">¿Cuál “${esc(it.n)}”?</h2>
    <p class="sub">Elige uno: después busco la misma marca y tamaño más barata en cada súper.</p>
    ${lista.length ? [...porMarca.entries()].map(([m, gs]) => `<h3 class="t">${esc(m)}</h3><div class="suLista">${gs.map(g => opcionHTML(g, 'suelige')).join('')}</div>`).join('')
      : '<p class="vacio">No encontré productos con ese nombre. Prueba escribiéndolo de otra forma.</p>'}
    <button class="btn" data-suquitar="${it.id}">Quitar del carro</button>`);
  window._suEligiendo = it.id;
}

function hojaCambiar(id, t) {
  const it = SU.carro.find(i => i.id === id);
  const sinMarca = { ...it, marca: '', tam: null };
  const conMarca = candidatos({ ...it, tam: null }, t);
  const otros = candidatos(sinMarca, t).filter(c => !conMarca.includes(c)).slice(0, 30);
  const fila = c => `<button class="suOpc" data-sufijar="${id}|${t}|${esc(c.p.id)}">${c.p.img ? `<img src="${esc(c.p.img)}" alt="" loading="lazy" onerror="this.remove()">` : '<span class="ph"></span>'}
    <span class="x"><b>${esc(c.p.n)}</b><small>${esc(fm(c.p.m))} · ${peso(c.v)}${c.p.u ? ' · ' + esc(c.p.u) : ''}</small></span></button>`;
  abrirHoja(`<h2 style="margin:0">${esc(it.n)} en ${TIENDAS[t].n}</h2>
    <p class="sub">Elige el producto que quieres comprar ahí.</p>
    ${conMarca.length ? `<h3 class="t">Misma marca</h3><div class="suLista">${conMarca.slice(0, 20).map(fila).join('')}</div>` : ''}
    ${otros.length ? `<h3 class="t">Otras opciones</h3><div class="suLista">${otros.map(fila).join('')}</div>` : ''}
    ${!conMarca.length && !otros.length ? '<p class="vacio">No encontré opciones en este supermercado.</p>' : ''}
    ${it.fijo && it.fijo[t] ? `<button class="btn" data-sufijar="${id}|${t}|">Volver a lo más barato automático</button>` : ''}`);
}

function hojaConfig() {
  abrirHoja(`<h2 style="margin:0">Súper y tarjetas</h2>
    <h3 class="t">Supermercados a cotizar</h3>
    ${Object.entries(TIENDAS).map(([t, T]) => `<label class="op"><span><span class="pt" style="background:${T.c}"></span>${T.n}
      <small>${T.auto ? (CAT_INFO[t] ? `${CAT_INFO[t].total.toLocaleString('es-CL')} productos con precio automático` : 'Sin datos todavía') : 'Precios a mano (no permite leerlos automáticamente)'}</small></span>
      <input type="checkbox" data-sutienda="${t}" ${SU.tiendas.includes(t) ? 'checked' : ''}></label>`).join('')}
    <h3 class="t">Mis tarjetas</h3>
    <p class="nota" style="margin:0 0 6px">Solo cuento los descuentos de las tarjetas que tienes.</p>
    ${REGLAS.tarjetas.map(([k, n]) => `<label class="op"><span>${esc(n)}</span><input type="checkbox" data-sutarjeta="${k}" ${SU.tarjetas.includes(k) ? 'checked' : ''}></label>`).join('')}
    <p class="nota" style="margin:10px 0 0">Descuentos revisados el ${esc(fechaCorta(REGLAS.revisado || ''))}. Confirma siempre las condiciones en caja.</p>
    <button class="btn pri" onclick="cerrarHoja()">Listo</button>`);
}

function hojaPegar() {
  abrirHoja(`<h2 style="margin:0">Pegar una lista</h2>
    <p class="sub">Un producto por línea. Puedes poner la cantidad al inicio: “2 leche colun”, “arroz grado 1”, “3 x atún”.</p>
    <textarea id="suTxt" class="suTxt v" rows="9" placeholder="2 leche colun entera&#10;arroz&#10;detergente omo 3 kg&#10;pan molde ideal"></textarea>
    <button class="btn pri" data-su="importar">Agregar al carro</button>`);
  setTimeout(() => $('#suTxt') && $('#suTxt').focus(), 50);
}

// agrega una línea de texto: si queda claro (marca y tamaño únicos) se cotiza; si no, queda "por definir"
function agregarTexto(linea) {
  let t = linea.replace(/^[\s\-•*·]+/, '').trim();
  let cant = 1;
  const m = t.match(/^(\d{1,2})\s*(x|un|unid|unidades)?\s+(.+)$/i);
  if (m && !UNIDAD.test(norm(m[1] + ' ' + m[3].split(' ')[0]))) { cant = +m[1]; t = m[3]; }
  if (!tokens(t).length) return null;
  const arr = buscarProd(t);
  const marca = marcaEn(t, arr);
  const tam = tamDe(t);
  const sinTam = norm(t).replace(/(\d),(\d)/g, '$1.$2').replace(UNIDAD, ' ');
  const q = tokens(sinTam).filter(w => !marca.split(' ').includes(w)).join(' ');
  const it = { id: nuevoId(), q, marca, tam, n: t.charAt(0).toUpperCase() + t.slice(1), cant, fijo: {}, manual: {} };
  const cands = buscarProd(q).filter(p => !marca || p._m === marca || p._m.includes(marca)).filter(p => !tam || (p.tam && p.tam.u === tam.u && Math.abs(p.tam.v - tam.v) <= tam.v * 0.12));
  const tamanos = new Set(cands.map(p => tamTxt(p.tam)));
  const marcas = new Set(cands.map(p => p._m).filter(Boolean));
  // se consulta si no hay resultados, si hay varias marcas y no dijo cuál, o varios tamaños y no dijo cuál
  if (!cands.length || (!marca && marcas.size > 1) || (!tam && tamanos.size > 1)) it.pend = true;
  if (!marca && marcas.size === 1 && cands.every(p => p._m)) it.marca = [...marcas][0];
  return it;
}

function textoLista() {
  const ps = planes(); const plan = ps.find(p => p.k === SU.k) || ps[ps.length - 1];
  const f = new Date(fechaCompra() + 'T12:00').toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric', month: 'long' });
  let s = `Lista de compras · ${f}\n`;
  if (!plan) return s + '\n' + SU.carro.map(i => `- ${i.cant} × ${i.n}`).join('\n');
  for (const t of plan.sub) {
    const tot = plan.tot[t];
    s += `\n${TIENDAS[t].n.toUpperCase()} · ${peso(tot.total)}${tot.desc ? ` (incluye −${peso(tot.desc)})` : ''}\n`;
    let pas = -1;
    [...plan.por[t]].sort((a, b) => pasilloDe(a) - pasilloDe(b)).forEach(l => {
      const pi = pasilloDe(l); if (pi !== pas) { s += `  ${pi === 99 ? 'Otros' : PASILLOS[pi][0]}\n`; pas = pi; }
      s += `   - ${l.it.cant} × ${l.p ? l.p.n : l.it.n} · ${peso(l.sub)}${l.p && l.p.nl ? ' (oferta)' : ''}\n`;
    });
  }
  if (plan.faltan.length) s += `\nNo encontrados: ${plan.faltan.map(i => i.n).join(', ')}\n`;
  const pend = SU.carro.filter(i => i.pend); if (pend.length) s += `Por definir: ${pend.map(i => i.n).join(', ')}\n`;
  return s + `\nTOTAL ${peso(plan.total)}\n`;
}

function hojaEnviar() {
  const txt = textoLista();
  abrirHoja(`<h2 style="margin:0">Enviar la lista</h2>
    <div class="det" style="max-height:40vh;overflow:auto">${esc(txt)}</div>
    <a class="btn pri" href="mailto:?subject=${encodeURIComponent('Lista de compras')}&body=${encodeURIComponent(txt)}">Enviar por correo</a>
    ${navigator.share ? '<button class="btn" data-su="compartir">Compartir (WhatsApp, Notas…)</button>' : ''}
    <button class="btn" data-su="copiar">Copiar</button>`);
}

// ---------- eventos ----------
function refrescar() { guardarSU(); if (S.vista === 'super') renderSuper(); }

document.addEventListener('click', e => {
  const b = e.target.closest('[data-su],[data-sudia],[data-suk],[data-suadd],[data-sulibre],[data-suit],[data-sucant],[data-suelegir],[data-suelige],[data-suquitar],[data-sucambiar],[data-sufijar]');
  if (!b) return;
  const ds = b.dataset;
  if (ds.su === 'config') return hojaConfig();
  if (ds.su === 'pegar') return hojaPegar();
  if (ds.su === 'enviar') return hojaEnviar();
  if (ds.su === 'vaciar') { if (confirm('¿Vaciar el carro?')) { SU.carro = []; refrescar(); } return; }
  if (ds.su === 'pend') { const p = SU.carro.find(i => i.pend); if (p) hojaElegir(p); return; }
  if (ds.su === 'importar') {
    const nuevos = $('#suTxt').value.split(/\n+/).map(agregarTexto).filter(Boolean);
    SU.carro.push(...nuevos); cerrarHoja(); refrescar();
    const p = nuevos.find(i => i.pend); if (p) setTimeout(() => hojaElegir(p), 300);
    return;
  }
  if (ds.su === 'compartir') { navigator.share({ title: 'Lista de compras', text: textoLista() }).catch(() => {}); return; }
  if (ds.su === 'copiar') { navigator.clipboard.writeText(textoLista()).then(() => { b.textContent = 'Copiada ✓'; }); return; }
  if (ds.sudia) { SU.dia = /^\d$/.test(ds.sudia) ? +ds.sudia : ds.sudia; return refrescar(); }
  if (ds.suk) { SU.k = +ds.suk; return refrescar(); }
  if (ds.suadd) { const p = CAT_POR[ds.suadd]; if (p) { SU.carro.push(itemDesdeProducto(p)); $('#suQ').value = ''; refrescar(); } return; }
  if (ds.sulibre) { const it = agregarTexto(ds.sulibre); if (it) { SU.carro.push(it); refrescar(); if (it.pend) hojaElegir(it); } return; }
  if (ds.suit) return hojaItem(ds.suit);
  if (ds.sucant) {
    const it = SU.carro.find(i => i.id === ds.sucant); if (!it) return;
    it.cant += +ds.d; if (it.cant < 1) SU.carro = SU.carro.filter(i => i !== it);
    return refrescar();
  }
  if (ds.suelegir) { const it = SU.carro.find(i => i.id === ds.suelegir); if (it) hojaElegir({ ...it, marca: '' }); window._suEligiendo = ds.suelegir; return; }
  if (ds.suelige) {
    const p = CAT_POR[ds.suelige]; const i = SU.carro.findIndex(x => x.id === window._suEligiendo);
    if (p && i >= 0) { const nuevo = itemDesdeProducto(p); nuevo.id = SU.carro[i].id; nuevo.cant = SU.carro[i].cant; nuevo.manual = SU.carro[i].manual || {}; SU.carro[i] = nuevo; }
    cerrarHoja(); refrescar();
    const p2 = SU.carro.find(x => x.pend); if (p2) setTimeout(() => hojaElegir(p2), 300);
    return;
  }
  if (ds.suquitar) { SU.carro = SU.carro.filter(i => i.id !== ds.suquitar); cerrarHoja(); return refrescar(); }
  if (ds.sucambiar) { const [id, t] = ds.sucambiar.split('|'); return hojaCambiar(id, t); }
  if (ds.sufijar) {
    const [id, t, pid] = ds.sufijar.split('|'); const it = SU.carro.find(i => i.id === id); if (!it) return;
    it.fijo = it.fijo || {}; if (pid) it.fijo[t] = pid; else delete it.fijo[t];
    refrescar(); return hojaItem(id);
  }
});
document.addEventListener('change', e => {
  const t = e.target;
  if (t.dataset.sutienda) { SU.tiendas = Object.keys(TIENDAS).filter(k => k === t.dataset.sutienda ? t.checked : SU.tiendas.includes(k)); refrescar(); }
  else if (t.dataset.sutarjeta) { SU.tarjetas = t.checked ? [...new Set([...SU.tarjetas, t.dataset.sutarjeta])] : SU.tarjetas.filter(x => x !== t.dataset.sutarjeta); refrescar(); }
  else if (t.dataset.suman) {
    const [id, tienda] = t.dataset.suman.split('|'); const it = SU.carro.find(i => i.id === id); if (!it) return;
    it.manual = it.manual || {}; const v = parseInt(String(t.value).replace(/\D/g, ''), 10);
    if (v > 0) it.manual[tienda] = v; else delete it.manual[tienda];
    refrescar();
  }
});
