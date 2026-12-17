'use strict';
/* Vista Mapa: locales con dirección, agrupados, y lista de lo más cercano a ti. */
let MAPA = null, CAPA = null, YO = null;
window.POS = JSON.parse(sessionStorage.getItem('desc_pos') || 'null'); // [lat, lng] de esta sesión

function cargarLeaflet() {
  if (window.L && L.markerClusterGroup) return Promise.resolve();
  const css = h => { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = h; document.head.appendChild(l); };
  const js = s => new Promise((ok, mal) => { const e = document.createElement('script'); e.src = s; e.onload = ok; e.onerror = mal; document.head.appendChild(e); });
  css('vendor/leaflet.css'); css('vendor/MarkerCluster.css');
  return js('vendor/leaflet.js').then(() => js('vendor/leaflet.markercluster.js'));
}

function distKm(a, b) {
  const r = Math.PI / 180, dLa = (b[0] - a[0]) * r, dLo = (b[1] - a[1]) * r;
  const h = Math.sin(dLa / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dLo / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
}
window.distItem = it => {
  if (!POS || !it.locales || !it.locales.length) return null;
  return Math.min(...it.locales.map(l => distKm(POS, l.ll)));
};
window.fmtDist = k => k == null ? '' : k < 1 ? `${Math.max(50, Math.round(k * 20) * 50)} m` : `${k < 10 ? k.toFixed(1).replace('.', ',') : Math.round(k)} km`;

const mapsURL = l => `https://maps.apple.com/?q=${encodeURIComponent(`${l.n ? l.n + ', ' : ''}${l.d}, ${l.c}, Chile`)}`;

// Locales en la hoja de detalle (los más cercanos primero)
window.localesHTML = it => {
  if (!it.locales || !it.locales.length) return '';
  const ls = [...it.locales].map(l => ({ ...l, k: POS ? distKm(POS, l.ll) : null })).sort((a, b) => (a.k ?? 0) - (b.k ?? 0));
  const filas = ls.slice(0, 8).map(l => `<a class="loc" href="${esc(mapsURL(l))}" target="_blank" rel="noopener">
      <span><b>${esc(l.n || l.d)}</b><small>${l.n ? esc(l.d) + ' · ' : ''}${esc(l.c)}${l.a ? ' · ubicación aproximada' : ''}</small></span>
      <span class="km">${l.k != null ? fmtDist(l.k) : ''}<i>Cómo llegar ›</i></span></a>`).join('');
  return `<h3 class="t">${ls.length === 1 ? 'Local' : `Locales (${ls.length})`}</h3>${filas}${ls.length > 8 ? `<p class="nota" style="margin:6px 0 0">y ${ls.length - 8} más en el mapa</p>` : ''}`;
};

function pinIcono(it, l) {
  const txt = it.pct ? `${it.pct}%` : '★';
  return L.divIcon({ className: 'pin' + (l.a ? ' aprox' : ''), iconSize: null,
    html: `<span style="--c:${COLORES[it.f] || '#777'}"><b>${txt}</b><em>${esc(it.comercio)}</em></span>` });
}

// Grupo de pines: cantidad + el mejor descuento del grupo ("Muu grill 40% y 11 más")
function grupoIcono(c) {
  const its = itemsDe(c.getAllChildMarkers());
  const top = its[0], n = its.length;
  const pie = top ? `<em>${esc(top.comercio)}${top.pct ? ` ${top.pct}%` : ''}${n > 1 ? ` <i>y ${n - 1} más</i>` : ''}</em>` : '';
  return L.divIcon({ html: `<span>${c.getChildCount()}</span>${pie}`, className: 'clu', iconSize: [40, 40] });
}

// Descuentos distintos de un grupo de pines, mejor % primero
function itemsDe(marcas) {
  const vistos = new Map();
  marcas.forEach(m => { const it = m.options.it; if (it && !vistos.has(it.uid)) vistos.set(it.uid, it); });
  return [...vistos.values()].sort((a, b) => (b.pct || 0) - (a.pct || 0));
}

function filaCerca(it, k) {
  return `<div class="cerca v" data-uid="${esc(it.uid)}" role="button" tabindex="0" style="--c:${COLORES[it.f] || '#777'}">
      <div class="lg">${logo(it)}</div>
      <div class="x"><b>${esc(it.comercio)}</b><small>${esc(it.titulo)}</small><small class="f"><i></i>${esc(nombreCorto(it.f))}</small></div>
      <div class="d">${it.pct ? `<b>${it.pct}%</b>` : ''}<span>${k != null ? fmtDist(k) : ''}</span></div></div>`;
}

// Al tocar un grupo que está en un mismo lugar (un mall) o ya muy cerca: lista de lo que hay ahí
function abrirGrupo(c) {
  const marcas = c.getAllChildMarkers();
  const lls = marcas.map(m => m.getLatLng());
  const mismoLugar = lls.every(p => distKm([p.lat, p.lng], [lls[0].lat, lls[0].lng]) < 0.15);
  if (!mismoLugar && MAPA.getZoom() < 17) { c.zoomToBounds({ padding: [30, 30] }); return; }
  const its = itemsDe(marcas);
  const lugar = marcas.map(m => m.options.l && m.options.l.n).find(n => n && /mall|plaza|center|arauco|kennedy|isidora|portal|vivo|mercado|borde/i.test(n));
  const k = POS ? distKm(POS, [lls[0].lat, lls[0].lng]) : null;
  abrirHoja(`<h2 style="margin:0 0 2px">${esc(lugar || 'En este lugar')}</h2>
    <p class="sub" style="margin:0 0 14px">${its.length} descuento${its.length === 1 ? '' : 's'}${k != null ? ' · a ' + fmtDist(k) : ''}</p>
    ${its.map(it => filaCerca(it, null)).join('')}`);
}

window.renderMapa = async filtrados => {
  const conLoc = filtrados.filter(i => i.locales && i.locales.length);
  const nLoc = conLoc.reduce((s, i) => s + i.locales.length, 0);
  $('#notaMapa').textContent = conLoc.length
    ? `${conLoc.length} de ${filtrados.length} descuentos tienen locales con dirección (${nLoc} puntos). Las cadenas que no publican sus locales y los descuentos online no aparecen.`
    : 'Ninguno de estos descuentos publica direcciones de locales.';
  try { await cargarLeaflet(); } catch {
    $('#notaMapa').textContent = 'No se pudo cargar el mapa. Revisa tu conexión.'; return;
  }
  if (!MAPA) {
    MAPA = L.map('mapa', { zoomControl: false, attributionControl: true }).setView(POS || [-33.43, -70.61], POS ? 14 : 11);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(MAPA);
    L.control.zoom({ position: 'bottomleft' }).addTo(MAPA);
    if (POS) marcarYo();
  } else {
    setTimeout(() => MAPA.invalidateSize(), 0);
  }
  if (CAPA) MAPA.removeLayer(CAPA);
  CAPA = L.markerClusterGroup({
    showCoverageOnHover: false, maxClusterRadius: 48, chunkedLoading: true,
    zoomToBoundsOnClick: false, spiderfyOnMaxZoom: false, iconCreateFunction: grupoIcono,
  });
  CAPA.on('clusterclick', e => abrirGrupo(e.layer));
  const pins = [];
  conLoc.forEach(it => it.locales.forEach(l => {
    const m = L.marker(l.ll, { icon: pinIcono(it, l), it, l });
    m.on('click', () => detalle(it.uid));
    pins.push(m);
  }));
  CAPA.addLayers(pins);
  MAPA.addLayer(CAPA);
  renderCercanos(conLoc);
};

function renderCercanos(conLoc) {
  const c = $('#cercanos');
  if (!POS) {
    c.innerHTML = `<div class="pideUbic v"><b>¿Qué tengo cerca?</b><p>Activa tu ubicación para ordenar los descuentos por distancia. Solo se usa en tu teléfono, no se guarda ni se envía.</p>
      <button class="btn pri" data-ubicar="1">Usar mi ubicación</button></div>`;
    return;
  }
  const arr = conLoc.map(it => ({ it, k: distItem(it) })).sort((a, b) => a.k - b.k).slice(0, 30);
  c.innerHTML = `<h2 style="margin:18px 0 10px">Más cerca de ti</h2>` + (arr.length ? arr.map(({ it, k }) => filaCerca(it, k)).join('')
    : '<p class="vacio">No hay locales con estos filtros.</p>');
}

function marcarYo() {
  if (!MAPA || !POS) return;
  if (YO) YO.setLatLng(POS);
  else YO = L.marker(POS, { icon: L.divIcon({ className: 'yo', html: '<i></i>', iconSize: [22, 22] }), zIndexOffset: 1000 }).addTo(MAPA);
}

window.ubicarme = () => {
  if (!navigator.geolocation) return alert('Tu navegador no permite obtener la ubicación.');
  $('#btnUbic').classList.add('buscando');
  navigator.geolocation.getCurrentPosition(p => {
    $('#btnUbic').classList.remove('buscando');
    POS = [p.coords.latitude, p.coords.longitude];
    sessionStorage.setItem('desc_pos', JSON.stringify(POS));
    if (MAPA) { marcarYo(); MAPA.setView(POS, 15); }
    render();
  }, err => {
    $('#btnUbic').classList.remove('buscando');
    alert(err.code === 1
      ? 'No diste permiso de ubicación. En el iPhone: Ajustes → Privacidad → Localización → Safari (o Descuentos) → "Mientras se usa".'
      : 'No se pudo obtener tu ubicación. Intenta de nuevo.');
  }, { enableHighAccuracy: true, timeout: 12000, maximumAge: 60000 });
};

document.addEventListener('click', e => {
  if (e.target.closest('#btnUbic,[data-ubicar]')) ubicarme();
});
