'use strict';
const VERSION = '3.0';

const CATS = [
  ['comida', 'Comida'], ['supermercado', 'Súper'], ['vestuario', 'Vestuario'], ['entretencion', 'Entretención'],
  ['viajes', 'Viajes'], ['belleza_salud', 'Belleza y salud'], ['hogar', 'Hogar'], ['tecnologia', 'Tecnología'],
  ['auto', 'Auto'], ['educacion', 'Educación'], ['mascotas', 'Mascotas'], ['servicios', 'Servicios'], ['otros', 'Otros'],
];
const CATN = Object.fromEntries(CATS);
const DIAS = ['', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];
const DIAS_L = ['', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'];
const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
const COLORES = { bancochile: '#3d7be0', scotiabank: '#e0453c', falabella: '#3fa45a', entel: '#ef7d2e', vtr: '#c8467b', wom: '#8a5ae6' };
const PALETAS = { pizarra: ['Pizarra', '#3b4350', '#f0b44c'], musgo: ['Musgo', '#434a3f', '#ff8f63'], greda: ['Greda', '#5b4f47', '#8fd3bd'] };
const PASO = 40;

const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const norm = s => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

const hoyD = new Date();
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const HOY = iso(hoyD);
const DOW_HOY = ((hoyD.getDay() + 6) % 7) + 1; // 1=lunes … 7=domingo

// ---------- estado ----------
const S = Object.assign({
  soloDia: false, verOtros: false, mod: '', orden: 'pct', apagadas: [], favs: [], pal: 'pizarra',
}, JSON.parse(localStorage.getItem('desc_estado') || '{}'));
Object.assign(S, { dia: 'hoy', cat: '', q: '', vista: 'hoy' }); // al abrir, siempre parte en hoy
const guardar = () => {
  const { dia, cat, q, vista, ...resto } = S;
  localStorage.setItem('desc_estado', JSON.stringify(resto));
};
const pintarPaleta = () => { document.body.dataset.p = S.pal; document.querySelector('meta[name=theme-color]').content = PALETAS[S.pal][1]; };

let DATA = { fuentes: [], items: [] };
let lista = [], mostrados = 0;

// ---------- utilidades ----------
const diaSel = () => S.dia === 'hoy' ? DOW_HOY : S.dia;
const diasEntre = (a, b) => Math.round((new Date(b + 'T12:00') - new Date(a + 'T12:00')) / 864e5);
const fechaCorta = s => { if (!s) return ''; const [y, m, d] = s.split('-'); return `${+d}/${+m}${y !== HOY.slice(0, 4) ? '/' + y.slice(2) : ''}`; };
const todosLosDias = it => !it.dias || !it.dias.length || it.dias.length === 7;
const esHasta = it => /hasta\s+(un\s+)?\d+\s*%/i.test(it.titulo || '');
function textoDias(d) {
  if (!d || !d.length || d.length === 7) return 'Todos los días';
  const s = [...d].sort((a, b) => a - b).join();
  if (s === '6,7') return 'Fines de semana';
  if (s === '1,2,3,4,5') return 'Lunes a viernes';
  return [...d].sort((a, b) => a - b).map(x => DIAS_L[x]).join(', ').replace(/, ([^,]*)$/, ' y $1');
}
const fuente = id => DATA.fuentes.find(f => f.fuente === id) || { nombre: id };
const nombreCorto = id => ({ vtr: 'VTR', wom: 'WOM', entel: 'Entel' }[id] || fuente(id).nombre);

// ---------- filtros ----------
function pasaBase(it, dia, sinDia) {
  if (S.apagadas.includes(it.f)) return false;
  if (it.hasta && it.hasta < HOY) return false;
  if (it.tipo === 'otro' && !S.verOtros) return false;
  if (S.dia === 'hoy' && !sinDia && it.desde && it.desde > HOY) return false;
  if (!sinDia && dia !== 'todos') {
    if (todosLosDias(it) ? S.soloDia : !it.dias.includes(dia)) return false;
  }
  if (S.mod && it.modalidad && it.modalidad.length && !it.modalidad.includes(S.mod)) return false;
  if (S.q) {
    const t = it._t || (it._t = norm([it.comercio, it.titulo, it.subcategoria, it.detalle, fuente(it.f).nombre].join(' ')));
    if (!S.q.split(/\s+/).every(p => t.includes(p))) return false;
  }
  return true;
}
const pasaCat = it => S.cat === 'fav' ? S.favs.includes(it.uid) : !S.cat || it.categoria === S.cat;

function ordenar(a, b) {
  if (S.orden === 'az') return a.comercio.localeCompare(b.comercio, 'es');
  if (S.orden === 'cerca' && window.POS) return (distItem(a) ?? 1e9) - (distItem(b) ?? 1e9) || (b.pct || 0) - (a.pct || 0);
  if (S.orden === 'vence') return (a.hasta || '9999').localeCompare(b.hasta || '9999') || (b.pct || 0) - (a.pct || 0);
  return (b.pct || 0) - (a.pct || 0) || (todosLosDias(a) - todosLosDias(b)) || esHasta(a) - esHasta(b);
}

// ---------- tarjetas ----------
function logo(it, cls = '') {
  const ini = esc((it.comercio || '?').trim().charAt(0).toUpperCase());
  const col = COLORES[it.f] || '#777';
  if (!it.imagen) return `<div class="ini ${cls}" style="--c:${col}">${ini}</div>`;
  return `<img src="${esc(it.imagen)}" alt="" loading="lazy" data-ini="${ini}" data-col="${col}" onerror="sinLogo(this)">`;
}
window.sinLogo = img => { img.outerHTML = `<div class="ini" style="--c:${img.dataset.col}">${img.dataset.ini}</div>`; };

function tarjeta(it) {
  const fav = S.favs.includes(it.uid);
  const pct = it.pct ? `<span class="r">${esHasta(it) ? '<i>hasta</i>' : ''}${it.pct}%</span>`
    : `<span class="r otro">${it.tipo === 'otro' ? 'Beneficio' : 'Oferta'}</span>`;
  let vence = '';
  if (it.hasta) { const n = diasEntre(HOY, it.hasta); if (n <= 5) vence = `<span class="vence">${n === 0 ? 'Último día' : `Quedan ${n} d`}</span>`; }
  const donde = it.modalidad?.length === 1 ? (it.modalidad[0] === 'online' ? 'Online' : 'En el local') : it.modalidad?.length === 2 ? 'Local y online' : '';
  return `<div class="c v" style="--c:${COLORES[it.f] || '#777'}" data-uid="${esc(it.uid)}" role="button" tabindex="0">
    <div class="im">${logo(it)}${pct}${vence}<button class="star ${fav ? 'on' : ''}" data-fav="${esc(it.uid)}" aria-label="Favorito">${fav ? '★' : '☆'}</button></div>
    <div class="x"><h3>${esc(it.comercio)}</h3><p>${esc(it.titulo)}</p><div class="b"><i></i>${esc(nombreCorto(it.f))}${donde ? ' · ' + donde : ''}</div></div></div>`;
}

// ---------- vistas ----------
function pintarCabecera() {
  const d = diaSel();
  $('#fecha').textContent = `${DIAS_L[DOW_HOY][0].toUpperCase() + DIAS_L[DOW_HOY].slice(1)} ${hoyD.getDate()} de ${MESES[hoyD.getMonth()]}`;
  let t;
  if (S.vista === 'semana') t = 'Tu semana de<br><em>descuentos</em>';
  else if (S.vista === 'mapa') t = 'Descuentos<br>cerca de <em>ti</em>';
  else if (S.vista === 'super') t = 'Cotiza tu<br><em>supermercado</em>';
  else if (S.cat === 'fav') t = 'Tus<br><em>favoritos</em>';
  else if (d === 'todos') t = 'Todos los<br><em>descuentos</em>';
  else if (S.dia === 'hoy') t = `Descuentos para<br>este <em>${DIAS_L[d]}</em>`;
  else t = `Descuentos para<br>el <em>${DIAS_L[d]}</em>`;
  $('#titulo').innerHTML = t;
  const dias = [['hoy', `Hoy · ${DIAS[DOW_HOY]}`], ...[1, 2, 3, 4, 5, 6, 7].filter(x => x !== DOW_HOY).map(x => [x, DIAS[x]]), ['todos', 'Cualquier día']];
  $('#fDias').innerHTML = dias.map(([v, t]) => `<button class="chip ${String(S.dia) === String(v) ? 'on' : ''}" data-dia="${v}">${t}</button>`).join('');
  $('#fDias').hidden = S.vista === 'semana' || S.vista === 'super';
  $('#buscaDesc').hidden = S.vista === 'super';
  document.querySelectorAll('#fMod button').forEach(b => b.classList.toggle('on', b.dataset.mod === S.mod));
  document.querySelectorAll('#nav button').forEach(b => b.classList.toggle('on',
    b.dataset.nav === (S.vista !== 'hoy' ? S.vista : S.cat === 'fav' ? 'fav' : 'hoy')));
}

function render() {
  pintarCabecera();
  $('#vistaInicio').hidden = S.vista !== 'hoy';
  $('#vistaSemana').hidden = S.vista !== 'semana';
  $('#vistaMapa').hidden = S.vista !== 'mapa';
  $('#vistaSuper').hidden = S.vista !== 'super';
  $('#filtros').hidden = S.vista === 'semana' || S.vista === 'super';
  if (S.vista === 'super') return renderSuper();
  $('#barraMod').hidden = S.vista === 'mapa';
  if (S.vista === 'semana') return renderSemana();

  const d = diaSel();
  const base = DATA.items.filter(it => pasaBase(it, d));
  const cuenta = {};
  base.forEach(it => { cuenta[it.categoria] = (cuenta[it.categoria] || 0) + 1; });
  const cats = CATS.filter(c => cuenta[c[0]]).sort((a, b) => cuenta[b[0]] - cuenta[a[0]]);
  $('#fCat').innerHTML = `<button class="chip ${!S.cat ? 'on' : ''}" data-cat="">Todo<small>${base.length}</small></button>`
    + `<button class="chip ${S.cat === 'fav' ? 'on' : ''}" data-cat="fav">★ Favoritos<small>${base.filter(i => S.favs.includes(i.uid)).length}</small></button>`
    + cats.map(([k, n]) => `<button class="chip ${S.cat === k ? 'on' : ''}" data-cat="${k}">${n}<small>${cuenta[k]}</small></button>`).join('');

  const filtrados = base.filter(pasaCat).sort(ordenar);
  if (S.vista === 'mapa') return renderMapa(filtrados.filter(i => !i.modalidad || !i.modalidad.length || i.modalidad.includes('presencial')));
  const c = $('#contenido');
  mostrados = 0; lista = [];

  if (!S.q && !S.cat) { // ---- vitrina ----
    if (!filtrados.length) { c.innerHTML = '<p class="vacio">No hay descuentos con estos filtros.</p>'; return; }
    const mejor = filtrados.find(i => i.pct && !esHasta(i)) || filtrados[0];
    const etiqueta = S.dia === 'hoy' ? 'Mayor descuento de hoy' : d === 'todos' ? 'Mayor descuento' : `Mayor descuento del ${DIAS_L[d]}`;
    let h = `<button class="hero v" data-uid="${esc(mejor.uid)}"><small>${etiqueta} · ${esc(fuente(mejor.f).nombre)}</small>
      <div class="p">${mejor.pct ? mejor.pct + '%' : ''}</div><div class="lg">${logo(mejor)}</div><h3>${esc(mejor.comercio)}</h3><p>${esc(mejor.titulo)}</p></button>`;
    const seccion = (titulo, arr, cat) => arr.length ? `<section><h2>${titulo}${cat !== undefined ? `<button data-cat="${cat}">Ver ${arr.length > 12 ? 'los ' + (cat ? cuenta[cat] : arr.length) : 'todo'}</button>` : ''}</h2>
      <div class="car">${arr.slice(0, 12).map(tarjeta).join('')}</div></section>` : '';
    if (d !== 'todos') h += seccion(`Especiales del ${DIAS_L[d]}`, filtrados.filter(i => !todosLosDias(i)));
    const pronto = filtrados.filter(i => i.hasta && diasEntre(HOY, i.hasta) <= 5).sort((a, b) => a.hasta.localeCompare(b.hasta));
    cats.forEach(([k, n], idx) => {
      h += seccion(n, filtrados.filter(i => i.categoria === k), k);
      if (idx === 1) h += seccion('Vencen pronto', pronto);
    });
    c.innerHTML = h;
    return;
  }
  // ---- lista ----
  lista = filtrados;
  const titulo = S.q ? `${lista.length} resultado${lista.length === 1 ? '' : 's'}` : `${lista.length} descuento${lista.length === 1 ? '' : 's'}`;
  c.innerHTML = `<div class="res"><span>${titulo}</span>
    <select class="v" id="orden" aria-label="Orden"><option value="pct">Mayor %</option><option value="vence">Vence antes</option><option value="az">A–Z</option>${window.POS ? '<option value="cerca">Más cerca</option>' : ''}</select></div>
    ${lista.length ? '<div class="grid" id="grid"></div>' : `<p class="vacio">${S.cat === 'fav' ? 'Aún no tienes favoritos. Toca la ☆ de un descuento para guardarlo aquí.' : 'No hay descuentos con estos filtros.'}</p>`}`;
  $('#orden').value = S.orden === 'cerca' && !window.POS ? 'pct' : S.orden;
  pintarMas();
}

function pintarMas() {
  const g = $('#grid');
  if (!g || mostrados >= lista.length) return;
  g.insertAdjacentHTML('beforeend', lista.slice(mostrados, mostrados + PASO).map(tarjeta).join(''));
  mostrados = Math.min(lista.length, mostrados + PASO);
}
new IntersectionObserver(e => { if (e[0].isIntersecting) pintarMas(); }, { rootMargin: '800px' }).observe($('#centinela'));

function renderSemana() {
  const por = [1, 2, 3, 4, 5, 6, 7].map(d => {
    const arr = DATA.items.filter(it => pasaBase(it, d)).filter(i => !todosLosDias(i)).sort(ordenar);
    return { d, arr };
  });
  const todos = DATA.items.filter(it => pasaBase(it, 'todos') && todosLosDias(it)).length;
  const max = Math.max(...por.map(x => x.arr.length), 1);
  const orden = [...por.slice(DOW_HOY - 1), ...por.slice(0, DOW_HOY - 1)];
  $('#vistaSemana').innerHTML = `<div class="sem"><p style="color:var(--tx2);margin:6px 0 0">Promociones propias de cada día. Además hay ${todos} que valen todos los días.</p>
    ${orden.map(({ d, arr }) => `<button class="dia v ${d === DOW_HOY ? 'hoy' : ''}" data-semdia="${d}">
      <span><b>${d === DOW_HOY ? 'Hoy' : DIAS[d]}</b><small>${DIAS_L[d]}</small></span>
      <span class="bar"><i style="width:${Math.round(arr.length / max * 100)}%"></i></span><span class="n">${arr.length}</span>
      <span class="top3">${arr.slice(0, 3).map(i => `${esc(i.comercio)} ${i.pct ? i.pct + '%' : ''}`).join(' · ')}</span></button>`).join('')}</div>`;
}

// ---------- hoja ----------
function abrirHoja(html) {
  $('#hoja').innerHTML = '<div class="agarre"></div>' + html;
  $('#hoja').hidden = $('#velo').hidden = false;
  $('#hoja').scrollTop = 0;
}
window.cerrarHoja = () => { $('#hoja').hidden = $('#velo').hidden = true; };
$('#velo').onclick = cerrarHoja;

function detalle(uid) {
  const it = DATA.items.find(x => x.uid === uid);
  if (!it) return;
  const fila = (k, v) => v ? `<dt>${k}</dt><dd>${esc(v)}</dd>` : '';
  const vig = [it.desde ? 'desde el ' + fechaCorta(it.desde) : '', it.hasta ? 'hasta el ' + fechaCorta(it.hasta) : ''].filter(Boolean).join(' ');
  const mod = it.modalidad?.length ? it.modalidad.map(m => m === 'online' ? 'Online' : 'En el local').join(' y ') : 'No indicado';
  const fav = S.favs.includes(uid);
  abrirHoja(`<div class="enc"><div class="lg">${logo(it)}</div><div><h2>${esc(it.comercio)}</h2><p class="sub">${esc(fuente(it.f).nombre)}</p></div></div>
    ${it.pct ? `<p class="pg">${esHasta(it) ? '<span style="font-size:16px;letter-spacing:0">hasta </span>' : ''}${it.pct}%</p>` : ''}
    <p style="margin:6px 0 0;font-weight:600">${esc(it.titulo)}</p>
    <dl>${fila('Días', textoDias(it.dias))}${fila('Dónde', mod)}${fila('Con', it.medio)}${fila('Tope', it.tope)}${fila('Vigencia', vig)}
    ${fila('Categoría', (CATN[it.categoria] || 'Otros') + (it.subcategoria ? ' · ' + it.subcategoria : ''))}${fila('Regiones', (it.regiones || []).join(', '))}</dl>
    ${it.detalle ? `<div class="det">${esc(it.detalle)}</div>` : ''}
    ${window.localesHTML ? localesHTML(it) : ''}
    ${it.url ? `<a class="btn pri" href="${esc(it.url)}" target="_blank" rel="noopener">Ver condiciones en el sitio</a>` : ''}
    <button class="btn" data-fav="${esc(uid)}">${fav ? '★ Quitar de favoritos' : '☆ Guardar en favoritos'}</button>`);
}

function ajustes() {
  const filas = DATA.fuentes.map(f => {
    const fecha = f.actualizado ? new Date(f.actualizado).toLocaleString('es-CL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—';
    return `<label class="op"><span><span class="pt" style="background:${COLORES[f.fuente] || '#999'}"></span>${esc(f.nombre)}
      <small>${f.total} descuentos · ${esc(fecha)}${f.error ? ' · la última actualización falló' : ''}</small></span>
      <input type="checkbox" data-fuente="${esc(f.fuente)}" ${S.apagadas.includes(f.fuente) ? '' : 'checked'}></label>`;
  }).join('');
  abrirHoja(`<h2 style="margin:0">Ajustes</h2>
    <h3 class="t">Mis bancos y compañías</h3>${filas}
    <h3 class="t">Filtros</h3>
    <label class="op"><span>Solo promociones propias del día<small>Oculta las que valen todos los días</small></span><input type="checkbox" id="optSoloDia" ${S.soloDia ? 'checked' : ''}></label>
    <label class="op"><span>Mostrar canjes y cuotas sin interés<small>Beneficios que no bajan el precio</small></span><input type="checkbox" id="optOtros" ${S.verOtros ? 'checked' : ''}></label>
    <h3 class="t">Colores</h3>
    <div class="pals">${Object.entries(PALETAS).map(([k, [n, bg, ac]]) => `<button class="v ${S.pal === k ? 'on' : ''}" data-pal="${k}"><i style="background:linear-gradient(90deg,${bg} 65%,${ac} 65%)"></i>${n}</button>`).join('')}</div>
    <h3 class="t">Actualización</h3>
    <p style="color:var(--tx2);font-size:13px;margin:4px 0">Se actualiza sola todos los días a las 7:00. Datos del ${DATA.generado ? new Date(DATA.generado).toLocaleString('es-CL') : '—'}.
      Para actualizar ahora toca el botón, luego <b>Run workflow</b> → <b>Run workflow</b>, espera unos 3 minutos y vuelve a abrir la app.</p>
    <a class="btn pri" href="https://github.com/francogonzalez556-max/Descuentos/actions/workflows/actualizar.yml" target="_blank" rel="noopener">Actualizar ahora</a>
    <p style="color:var(--tx2);font-size:12px;margin:14px 0 0">Revisa siempre las condiciones en el sitio de cada banco antes de pagar. Versión ${VERSION}.</p>
    <button class="btn" onclick="cerrarHoja()">Listo</button>`);
}

// ---------- eventos ----------
function cambio() { guardar(); render(); }
function alInicio() { window.scrollTo({ top: 0 }); }

document.addEventListener('click', e => {
  const b = e.target.closest('[data-fav],[data-dia],[data-cat],[data-mod],[data-nav],[data-semdia],[data-pal],[data-uid],#btnAjustes');
  if (!b) return;
  if (b.id === 'btnAjustes') return ajustes();
  if (b.dataset.fav) {
    e.stopPropagation();
    const u = b.dataset.fav;
    S.favs = S.favs.includes(u) ? S.favs.filter(x => x !== u) : [...S.favs, u];
    guardar();
    const on = S.favs.includes(u);
    document.querySelectorAll(`[data-fav="${CSS.escape(u)}"]`).forEach(x => {
      if (x.classList.contains('star')) { x.classList.toggle('on', on); x.textContent = on ? '★' : '☆'; }
      else x.textContent = on ? '★ Quitar de favoritos' : '☆ Guardar en favoritos';
    });
    return;
  }
  if (b.dataset.dia !== undefined) { S.dia = /^\d$/.test(b.dataset.dia) ? +b.dataset.dia : b.dataset.dia; return cambio(); }
  if (b.dataset.cat !== undefined) { S.cat = b.dataset.cat; cambio(); return alInicio(); }
  if (b.dataset.mod !== undefined) { S.mod = b.dataset.mod; return cambio(); }
  if (b.dataset.semdia) { S.vista = 'hoy'; S.dia = +b.dataset.semdia === DOW_HOY ? 'hoy' : +b.dataset.semdia; S.cat = ''; cambio(); return alInicio(); }
  if (b.dataset.pal) { S.pal = b.dataset.pal; pintarPaleta(); guardar(); return ajustes(); }
  if (b.dataset.nav) {
    const n = b.dataset.nav;
    if (n === 'bancos') return ajustes();
    if (n === 'super') Object.assign(S, { vista: 'super', q: '' });
    if (n === 'hoy') Object.assign(S, { vista: 'hoy', dia: 'hoy', cat: '', q: '' });
    if (n === 'semana') Object.assign(S, { vista: 'semana', q: '' });
    if (n === 'mapa') Object.assign(S, { vista: 'mapa', cat: S.cat === 'fav' ? '' : S.cat });
    if (n === 'fav') Object.assign(S, { vista: 'hoy', cat: 'fav', dia: 'todos' });
    $('#q').value = S.q;
    cambio(); return alInicio();
  }
  if (b.dataset.uid) detalle(b.dataset.uid);
});
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.dataset.uid) detalle(e.target.dataset.uid); });
document.addEventListener('change', e => {
  const t = e.target;
  if (t.dataset.fuente) {
    S.apagadas = t.checked ? S.apagadas.filter(x => x !== t.dataset.fuente) : [...new Set([...S.apagadas, t.dataset.fuente])];
    cambio();
  } else if (t.id === 'optSoloDia') { S.soloDia = t.checked; cambio(); }
  else if (t.id === 'optOtros') { S.verOtros = t.checked; cambio(); }
  else if (t.id === 'orden') { S.orden = t.value; cambio(); }
});
let tq;
$('#q').addEventListener('input', e => {
  clearTimeout(tq);
  tq = setTimeout(() => { S.q = norm(e.target.value.trim()); if (S.vista === 'semana') S.vista = 'hoy'; render(); }, 180);
});

// ---------- carga ----------
async function cargar() {
  try {
    const r = await fetch('data.json', { cache: 'no-cache' });
    DATA = await r.json();
    DATA.items.forEach(it => { it.uid = it.f + ':' + it.id; });
  } catch {
    $('#contenido').innerHTML = '<p class="vacio">No se pudieron cargar los descuentos. Revisa tu conexión.</p>';
    return;
  }
  render();
}
pintarPaleta();
cargar();

if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js');
