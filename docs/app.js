'use strict';
const VERSION = '1.1';

const CATS = [
  ['comida', '🍽️', 'Comida'], ['supermercado', '🛒', 'Súper'], ['vestuario', '👕', 'Vestuario'],
  ['entretencion', '🎬', 'Entretención'], ['viajes', '✈️', 'Viajes'], ['belleza_salud', '💆', 'Belleza y salud'],
  ['hogar', '🏠', 'Hogar'], ['tecnologia', '📱', 'Tecnología'], ['auto', '⛽', 'Auto'],
  ['educacion', '🎓', 'Educación'], ['mascotas', '🐾', 'Mascotas'], ['servicios', '🧾', 'Servicios'], ['otros', '✨', 'Otros'],
];
const CAT = Object.fromEntries(CATS.map(c => [c[0], c]));
const DIAS = ['', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom'];
const DIAS_L = ['', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'];
const COLORES = { bancochile: '#2a64d6', scotiabank: '#e0262e', falabella: '#2f9e44', entel: '#f27420', vtr: '#c2185b', wom: '#7b3fe4' };
const PASO = 50;

const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const norm = s => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

const hoyD = new Date();
const HOY = `${hoyD.getFullYear()}-${String(hoyD.getMonth() + 1).padStart(2, '0')}-${String(hoyD.getDate()).padStart(2, '0')}`;
const DOW_HOY = ((hoyD.getDay() + 6) % 7) + 1; // 1=lunes … 7=domingo

// ---------- estado ----------
const guardado = JSON.parse(localStorage.getItem('desc_estado') || '{}');
const S = Object.assign({
  dia: 'hoy',          // 'hoy' | 1..7 | 'todos'
  soloDia: false,      // excluir promos válidas todos los días
  verOtros: false,     // mostrar canjes, cuotas sin interés, etc.
  cat: '',             // '' | categoría | 'fav'
  mod: '',
  orden: 'pct',
  q: '',
  apagadas: [],        // fuentes desactivadas
  favs: [],
}, guardado);
S.q = '';
S.dia = 'hoy'; // al abrir siempre parte en el día de hoy
const guardar = () => localStorage.setItem('desc_estado', JSON.stringify(S));

let DATA = { fuentes: [], items: [] };
let filtrados = [];
let mostrados = 0;

// ---------- utilidades ----------
function diasEntre(a, b) { return Math.round((new Date(b + 'T12:00') - new Date(a + 'T12:00')) / 864e5); }
function fechaCorta(iso) { if (!iso) return ''; const [y, m, d] = iso.split('-'); return `${+d}/${+m}${y !== HOY.slice(0, 4) ? '/' + y.slice(2) : ''}`; }
function textoDias(d) {
  if (!d || !d.length || d.length === 7) return 'Todos los días';
  const s = [...d].sort();
  if (s.join() === '6,7') return 'Fines de semana';
  if (s.join() === '1,2,3,4,5') return 'Lunes a viernes';
  return s.map(x => DIAS_L[x]).join(', ').replace(/, ([^,]*)$/, ' y $1');
}
function fuenteDe(id) { return DATA.fuentes.find(f => f.fuente === id) || { nombre: id }; }

// ---------- filtro ----------
function aplica(it) {
  if (S.apagadas.includes(it.f)) return false;
  if (it.hasta && it.hasta < HOY) return false;
  if (it.tipo === 'otro' && !S.verOtros) return false;
  const dia = S.dia === 'hoy' ? DOW_HOY : S.dia;
  if (S.dia === 'hoy' && it.desde && it.desde > HOY) return false;
  if (dia !== 'todos') {
    const todos = !it.dias || !it.dias.length || it.dias.length === 7;
    if (todos ? S.soloDia : !it.dias.includes(dia)) return false;
  }
  if (S.cat === 'fav') { if (!S.favs.includes(it.uid)) return false; }
  else if (S.cat && it.categoria !== S.cat) return false;
  if (S.mod && it.modalidad && it.modalidad.length && !it.modalidad.includes(S.mod)) return false;
  if (S.q) {
    const t = it._t || (it._t = norm([it.comercio, it.titulo, it.subcategoria, it.detalle].join(' ')));
    if (!S.q.split(/\s+/).every(p => t.includes(p))) return false;
  }
  return true;
}

function ordenar(a, b) {
  if (S.orden === 'az') return a.comercio.localeCompare(b.comercio, 'es');
  if (S.orden === 'vence') return (a.hasta || '9999').localeCompare(b.hasta || '9999') || (b.pct || 0) - (a.pct || 0);
  // mayor %: a igual %, primero los propios del día elegido
  const d = (b.pct || 0) - (a.pct || 0);
  if (d) return d;
  return (a.dias?.length || 9) - (b.dias?.length || 9);
}

function filtrar() {
  filtrados = DATA.items.filter(aplica).sort(ordenar);
  mostrados = 0;
  $('#lista').innerHTML = '';
  pintarMas();
  const dia = S.dia === 'hoy' ? `hoy ${DIAS_L[DOW_HOY]}` : S.dia === 'todos' ? 'cualquier día' : `los ${DIAS_L[S.dia]}`;
  $('#resumen').textContent = `${filtrados.length} descuento${filtrados.length === 1 ? '' : 's'} para ${dia}`;
  $('#vacio').hidden = filtrados.length > 0 || !DATA.items.length;
}

// ---------- tarjetas ----------
function tarjeta(it) {
  const f = fuenteDe(it.f);
  const c = COLORES[it.f] || '#777';
  const cat = CAT[it.categoria] || CAT.otros;
  const tags = [`<span class="tag f" style="--c:${c}">${esc(f.nombre)}</span>`];
  if (it.dias && it.dias.length && it.dias.length < 7) tags.push(`<span class="tag ${it.dias.includes(DOW_HOY) ? 'hoy' : ''}">${esc(textoDias(it.dias))}</span>`);
  if (it.modalidad?.length === 1) tags.push(`<span class="tag">${it.modalidad[0] === 'online' ? '🛒 Online' : '🏬 En el lugar'}</span>`);
  if (it.hasta) {
    const n = diasEntre(HOY, it.hasta);
    if (n <= 7) tags.push(`<span class="tag urg">${n === 0 ? 'Último día' : `Vence en ${n} día${n === 1 ? '' : 's'}`}</span>`);
  }
  if (it.desde && it.desde > HOY) tags.push(`<span class="tag">Desde ${fechaCorta(it.desde)}</span>`);
  const ini = esc((it.comercio || '?').trim().charAt(0).toUpperCase());
  const logo = it.imagen ? `<div class="logo" style="background-image:url('${esc(it.imagen)}')"></div>` : `<div class="logo">${cat[1] || ini}</div>`;
  const hasta = /hasta\s+\d+\s*%/i.test(it.titulo || '');
  const pct = it.pct ? `<div class="pct">${hasta ? '<small>hasta</small>' : ''}${it.pct}%<small>dcto.</small></div>` : '';
  const fav = S.favs.includes(it.uid);
  return `<li class="it" style="--c:${c}" data-uid="${esc(it.uid)}">${logo}
    <div class="cuerpo"><div class="com">${esc(it.comercio)}</div><div class="tit">${esc(it.titulo)}</div><div class="meta">${tags.join('')}</div></div>
    ${pct}<button class="fav ${fav ? 'on' : ''}" data-fav="${esc(it.uid)}" aria-label="Favorito">${fav ? '★' : '☆'}</button></li>`;
}

function pintarMas() {
  const lote = filtrados.slice(mostrados, mostrados + PASO);
  $('#lista').insertAdjacentHTML('beforeend', lote.map(tarjeta).join(''));
  mostrados += lote.length;
}

new IntersectionObserver(e => { if (e[0].isIntersecting && mostrados < filtrados.length) pintarMas(); }, { rootMargin: '600px' })
  .observe($('#centinela'));

// ---------- hoja de detalle ----------
function abrirHoja(html) {
  $('#hoja').innerHTML = '<div class="agarre"></div>' + html;
  $('#hoja').hidden = $('#velo').hidden = false;
  $('#hoja').scrollTop = 0;
}
function cerrarHoja() { $('#hoja').hidden = $('#velo').hidden = true; }
$('#velo').onclick = cerrarHoja;

function detalle(uid) {
  const it = DATA.items.find(x => x.uid === uid);
  if (!it) return;
  const f = fuenteDe(it.f);
  const cat = CAT[it.categoria] || CAT.otros;
  const fila = (k, v) => v ? `<dt>${k}</dt><dd>${esc(v)}</dd>` : '';
  const vig = it.desde || it.hasta ? `${it.desde ? 'desde ' + fechaCorta(it.desde) : ''}${it.desde && it.hasta ? ' ' : ''}${it.hasta ? 'hasta ' + fechaCorta(it.hasta) : ''}` : '';
  const mod = it.modalidad?.length ? it.modalidad.map(m => m === 'online' ? 'Online' : 'En el lugar').join(' y ') : 'No indicado';
  abrirHoja(`<h2>${esc(it.comercio)}</h2><p class="sub">${esc(it.titulo)}</p>
    <dl>${fila('Con', f.nombre)}${fila('Medio', it.medio)}${fila('Días', textoDias(it.dias))}${fila('Dónde', mod)}
    ${fila('Vigencia', vig)}${fila('Tope', it.tope)}${fila('Categoría', cat[2] + (it.subcategoria ? ' · ' + it.subcategoria : ''))}
    ${fila('Regiones', (it.regiones || []).join(', '))}</dl>
    ${it.detalle ? `<div class="det">${esc(it.detalle)}</div>` : ''}
    ${it.url ? `<a class="btn pri" href="${esc(it.url)}" target="_blank" rel="noopener">Ver condiciones en el sitio</a>` : ''}
    <button class="btn" data-fav="${esc(it.uid)}">${S.favs.includes(it.uid) ? '★ Quitar de favoritos' : '☆ Guardar en favoritos'}</button>`);
}

function ajustes() {
  const filas = DATA.fuentes.map(f => {
    const fecha = f.actualizado ? new Date(f.actualizado).toLocaleDateString('es-CL', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—';
    return `<label class="op"><span><span style="color:${COLORES[f.fuente] || '#999'}">●</span> ${esc(f.nombre)}
      <small>${f.total} descuentos · actualizado ${esc(fecha)}${f.error ? ' · ⚠️ falló la última actualización' : ''}</small></span>
      <input type="checkbox" data-fuente="${esc(f.fuente)}" ${S.apagadas.includes(f.fuente) ? '' : 'checked'}></label>`;
  }).join('');
  abrirHoja(`<h2>Mis bancos y compañías</h2><p class="sub">Desmarca los que no quieras ver.</p>${filas}
    <label class="op"><span>Solo promociones propias del día<small>Oculta las que valen todos los días al elegir un día</small></span>
      <input type="checkbox" id="optSoloDia" ${S.soloDia ? 'checked' : ''}></label>
    <label class="op"><span>Mostrar canjes y cuotas sin interés<small>Beneficios que no son un descuento en el precio</small></span>
      <input type="checkbox" id="optOtros" ${S.verOtros ? 'checked' : ''}></label>
    <p class="sub" style="margin-top:14px">Datos generados el ${DATA.generado ? new Date(DATA.generado).toLocaleString('es-CL') : '—'}. Versión ${VERSION}.<br>
    Revisa siempre las condiciones en el sitio de cada banco antes de pagar.</p>
    <a class="btn pri" href="https://github.com/francogonzalez556-max/Descuentos/actions/workflows/actualizar.yml" target="_blank" rel="noopener">↻ Actualizar ahora</a>
    <p class="sub" style="font-size:13px;margin-top:6px">Se actualiza sola todos los días a las 7:00. Para hacerlo ahora: en GitHub toca <b>Run workflow</b> → <b>Run workflow</b>, espera ~3 minutos y vuelve a abrir la app.</p>
    <button class="btn" onclick="cerrarHoja()">Listo</button>`);
}
$('#btnAjustes').onclick = ajustes;

// ---------- filtros ----------
function pintarFiltros() {
  const dias = [['hoy', `Hoy · ${DIAS[DOW_HOY]}`], ...[1, 2, 3, 4, 5, 6, 7].filter(d => d !== DOW_HOY).map(d => [d, DIAS[d]]), ['todos', 'Cualquier día']];
  $('#fDias').innerHTML = dias.map(([v, t]) => `<button class="chip ${String(S.dia) === String(v) ? 'on' : ''}" data-dia="${v}">${t}</button>`).join('');
  const cats = [['', '', 'Todo'], ['fav', '★', 'Favoritos'], ...CATS.filter(c => DATA.items.some(i => i.categoria === c[0]))];
  $('#fCat').innerHTML = cats.map(([v, e, t]) => `<button class="chip ${S.cat === v ? 'on' : ''}" data-cat="${v}">${e ? e + ' ' : ''}${t}</button>`).join('');
  document.querySelectorAll('#fMod button').forEach(b => b.classList.toggle('on', b.dataset.v === S.mod));
  $('#orden').value = S.orden;
  $('#fFuente').innerHTML = DATA.fuentes.filter(f => f.total).map(f =>
    `<button class="chip ${S.apagadas.includes(f.fuente) ? 'off' : ''}" data-fte="${esc(f.fuente)}"><span class="pt" style="background:${COLORES[f.fuente] || '#999'}"></span>${esc(f.nombre)}</button>`).join('');
}

function cambio() { guardar(); pintarFiltros(); filtrar(); }

document.addEventListener('click', e => {
  const b = e.target.closest('button,[data-uid]');
  if (!b) return;
  if (b.dataset.dia) { S.dia = /^\d$/.test(b.dataset.dia) ? +b.dataset.dia : b.dataset.dia; return cambio(); }
  if (b.dataset.cat !== undefined && b.matches('[data-cat]')) { S.cat = b.dataset.cat; return cambio(); }
  if (b.parentElement?.id === 'fMod') { S.mod = b.dataset.v; return cambio(); }
  if (b.dataset.fte) {
    const f = b.dataset.fte;
    S.apagadas = S.apagadas.includes(f) ? S.apagadas.filter(x => x !== f) : [...S.apagadas, f];
    return cambio();
  }
  if (b.dataset.fav) {
    e.stopPropagation();
    const u = b.dataset.fav;
    S.favs = S.favs.includes(u) ? S.favs.filter(x => x !== u) : [...S.favs, u];
    guardar();
    document.querySelectorAll(`[data-fav="${CSS.escape(u)}"]`).forEach(x => {
      const on = S.favs.includes(u);
      if (x.classList.contains('fav')) { x.classList.toggle('on', on); x.textContent = on ? '★' : '☆'; }
      else x.textContent = on ? '★ Quitar de favoritos' : '☆ Guardar en favoritos';
    });
    if (S.cat === 'fav') filtrar();
    return;
  }
  if (b.dataset.uid) detalle(b.dataset.uid);
});

document.addEventListener('change', e => {
  if (e.target.dataset.fuente) {
    const f = e.target.dataset.fuente;
    S.apagadas = e.target.checked ? S.apagadas.filter(x => x !== f) : [...new Set([...S.apagadas, f])];
    cambio();
  } else if (e.target.id === 'optSoloDia') { S.soloDia = e.target.checked; cambio(); }
  else if (e.target.id === 'optOtros') { S.verOtros = e.target.checked; cambio(); }
});
$('#orden').onchange = e => { S.orden = e.target.value; cambio(); };
let tq;
$('#q').oninput = e => { clearTimeout(tq); tq = setTimeout(() => { S.q = norm(e.target.value.trim()); filtrar(); }, 150); };

// ---------- carga ----------
async function cargar() {
  try {
    const r = await fetch('data.json', { cache: 'no-cache' });
    DATA = await r.json();
    DATA.items.forEach(it => { it.uid = it.f + ':' + it.id; });
  } catch (err) {
    $('#resumen').textContent = 'No se pudieron cargar los datos. Revisa tu conexión.';
    return;
  }
  pintarFiltros();
  filtrar();
}
cargar();

if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js');
