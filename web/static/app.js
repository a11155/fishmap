const map = L.map('map', { preferCanvas: true }).setView([30.45, -97.1], 8);
const ESRI = 'https://server.arcgisonline.com/ArcGIS/rest/services/';
const WATER_CREDIT = 'Water bodies &copy; OpenStreetMap contributors';

// place names go above the water bodies so lakes don't hide town names
map.createPane('labels');
map.getPane('labels').style.zIndex = 450;
map.getPane('labels').style.pointerEvents = 'none';

const baseLayers = {
  'Light gray': L.layerGroup([
    L.tileLayer(ESRI + 'Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}', {
      maxZoom: 16, attribution: `Tiles &copy; Esri &middot; ${WATER_CREDIT}`,
    }),
    L.tileLayer(ESRI + 'Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}', { maxZoom: 16, pane: 'labels' }),
  ]),
  Streets: L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19, attribution: '&copy; OpenStreetMap contributors',
  }),
  Satellite: L.tileLayer(ESRI + 'World_Imagery/MapServer/tile/{z}/{y}/{x}', {
    maxZoom: 18, attribution: `Imagery &copy; Esri &middot; ${WATER_CREDIT}`,
  }),
};

function savedBaseLayer() {
  try {
    const name = localStorage.getItem('fishmap.baseLayer');
    return name in baseLayers ? name : 'Light gray';
  } catch {
    return 'Light gray';
  }
}

let baseLayerName = savedBaseLayer();
baseLayers[baseLayerName].addTo(map);
L.control.layers(baseLayers, null, { position: 'topright' }).addTo(map);

let regionOutline = null;
let regionBounds = null;
const outlineColor = () => (baseLayerName === 'Satellite' ? '#ffffff' : '#1b3a57');

map.on('baselayerchange', (e) => {
  baseLayerName = e.name;
  try { localStorage.setItem('fishmap.baseLayer', e.name); } catch { /* private mode */ }
  regionOutline?.setStyle({ color: outlineColor() });
});

const legend = L.control({ position: 'bottomright' });
legend.onAdd = () => {
  const div = L.DomUtil.create('div', 'legend');
  div.innerHTML = `
    <details ${window.matchMedia('(max-width: 700px)').matches ? '' : 'open'}>
      <summary>Legend</summary>
      <div><span class="swatch lake"></span>Lake</div>
      <div><span class="swatch dot"></span>Small lake (zoomed out)</div>
      <div><span class="swatch river"></span>River or stream</div>
      <div><span class="swatch faint"></span>Fewer than 5 records</div>
      <div><span class="swatch selected"></span>Selected</div>
      <div><span class="swatch outline"></span>Study region</div>
    </details>`;
  L.DomEvent.disableClickPropagation(div);
  return div;
};
legend.addTo(map);

const panel = document.getElementById('panel');
const searchBox = document.getElementById('search');
const layers = {};
let selected = new Map();
let waterLayer = null;
const dots = {};
const dotLayer = L.layerGroup().addTo(map);
let currentWaterbody = null;
const history = [];

function baseStyle(props) {
  const faint = props.n_records < 5;
  return props.kind === 'lake'
    ? { color: '#1b5e8c', weight: 1, opacity: faint ? 0.5 : 1, fillColor: '#4a90c2', fillOpacity: faint ? 0.2 : 0.5 }
    : { color: '#3d8fd1', weight: map.getZoom() < 9 ? 1.2 : 2, opacity: faint ? 0.4 : 0.85 };
}

// lakes under 1 km² are a few pixels wide when zoomed out, so they're drawn as dots until zoom 11
function isSmallLake(props) {
  return props.kind === 'lake' && (props.area_km2 || 0) < 1;
}

// selected maps id -> strength in 0..1 (1 for a clicked lake, scaled by records on a species page)
function styleFor(id) {
  const style = baseStyle(layers[id].feature.properties);
  if (selected.has(id)) {
    const strength = selected.get(id);
    return { color: '#e07b00', weight: 2 + 2 * strength, opacity: 1, fillColor: '#f5a623', fillOpacity: 0.3 + 0.5 * strength };
  }
  if (selected.size) return { ...style, opacity: style.opacity * 0.35, fillOpacity: (style.fillOpacity || 0) * 0.35 };
  return style;
}

// small streams only show up once you zoom in, otherwise the map is a blue mesh
function minZoom(props) {
  if (props.kind === 'lake' || props.n_records >= 20) return 0;
  return props.n_records >= 5 ? 9 : 10;
}

function toggle(group, layer, visible) {
  if (visible && !group.hasLayer(layer)) group.addLayer(layer);
  if (!visible && group.hasLayer(layer)) group.removeLayer(layer);
}

function updateVisibility() {
  if (!waterLayer) return;
  const zoom = map.getZoom();
  Object.entries(layers).forEach(([id, layer]) => {
    const props = layer.feature.properties;
    const visible = selected.has(id) || zoom >= minZoom(props);
    const asDot = Boolean(dots[id]) && !selected.has(id) && zoom < 11;
    toggle(waterLayer, layer, visible && !asDot);
    if (dots[id]) toggle(dotLayer, dots[id], visible && asDot);
  });
}

function restyle() {
  Object.keys(layers).forEach((id) => layers[id].setStyle(styleFor(id)));
  const dim = selected.size > 0;
  Object.values(dots).forEach((dot) => dot.setStyle({ opacity: dim ? 0.35 : 1, fillOpacity: dim ? 0.3 : 0.9 }));
}

function escape(text) {
  const div = document.createElement('div');
  div.textContent = text ?? '';
  return div.innerHTML;
}

async function api(path) {
  const response = await fetch('/api/' + path);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.detail || response.statusText);
  }
  return response.json();
}

function show(html, remember = true) {
  if (remember && panel.innerHTML) history.push({ html: panel.innerHTML, waterbody: currentWaterbody });
  panel.innerHTML = (history.length ? '<button class="back">&larr; Back</button>' : '') + html;
  panel.scrollTop = 0;
}

function highlight(strengths) {
  selected = new Map(Object.entries(strengths).filter(([id]) => layers[id]));
  updateVisibility();
  restyle();
  selected.forEach((_, id) => layers[id].bringToFront());
}

function frame(bounds) {
  const sw = map.latLngToContainerPoint(bounds.getSouthWest());
  const ne = map.latLngToContainerPoint(bounds.getNorthEast());
  const tiny = Math.abs(ne.x - sw.x) < 40 && Math.abs(sw.y - ne.y) < 40;
  if (tiny || !map.getBounds().intersects(bounds)) map.fitBounds(bounds, { maxZoom: 13, padding: [30, 30] });
}

function lastSeen(date) {
  return date ? 'last seen ' + date.slice(0, 7) : 'no date';
}

function photo(url, cls = '') {
  return url ? `<img class="${cls}" src="${escape(url)}" alt="">` : '<div class="no-photo"></div>';
}

function fishRecommendations(seed, items) {
  const fish = items.map((s) => `
    <li><button type="button" class="recommendation" data-species="${s.key}">
      ${photo(s.photo)}
      <span>
        <span class="name">${escape(s.common || s.scientific)}</span>
        <span class="sci">${escape(s.scientific)}</span>
        <span class="stats">${Math.round(s.similarity * 100)}% similarity &middot;
          ${s.shared_waterbodies} shared water ${s.shared_waterbodies === 1 ? 'body' : 'bodies'}</span>
      </span>
    </button></li>`).join('');
  return `<section class="recommendations" aria-label="Similar fish">
    <h2>Similar fish</h2>
    <p class="muted">Based on shared lakes and rivers with ${escape(seed.common || seed.scientific)}.</p>
    ${fish ? `<ul>${fish}</ul>` : '<p class="muted">No other fish share recorded water bodies yet.</p>'}
  </section>`;
}

function riverRecommendations(seed, items) {
  const rivers = items.map((w) => `
    <li><button type="button" class="recommendation" data-waterbody="${escape(w.id)}">
      <span>
        <span class="name">${escape(w.name)}</span>
        <span class="stats">${Math.round(w.similarity * 100)}% similarity &middot;
          ${w.shared_species} shared fish species</span>
      </span>
    </button></li>`).join('');
  return `<section class="recommendations" aria-label="Similar rivers">
    <h2>Similar rivers</h2>
    <p class="muted">Based on fish species shared with ${escape(seed.name)}.</p>
    ${rivers ? `<ul>${rivers}</ul>` : '<p class="muted">No other rivers share recorded fish species yet.</p>'}
  </section>`;
}

async function showWaterbody(id, ranking = 'recency', remember = true) {
  const wb = await api(`waterbodies/${encodeURIComponent(id)}?ranking=${ranking}`);
  highlight({ [id]: 1 });
  if (layers[id]) frame(layers[id].getBounds());

  const fish = wb.species.map((s) => `
    <li class="fish" data-species="${s.key}">
      ${photo(s.photo)}
      <div>
        <div class="name">${escape(s.common || s.scientific)} ${s.tpwd_listed ? '<span class="tag">TPWD</span>' : ''}</div>
        <div class="sci">${escape(s.scientific)}</div>
        <div class="stats">${s.n_records ? `${s.n_records} records, ${lastSeen(s.last_date)}` : 'listed by TPWD only'}
          ${s.sources.length ? ' &middot; ' + s.sources.slice(0, 2).map(([name, n]) => `${escape(name)} (${n})`).join(', ') : ''}</div>
      </div>
    </li>`).join('');

  show(`
    <h2>${escape(wb.name)}</h2>
    <p class="muted">${wb.kind}${wb.area_km2 ? `, ${wb.area_km2.toFixed(1)} km&sup2;` : ''} &middot;
      ${wb.n_species} species &middot; ${wb.n_records} records</p>
    <label>Rank by
      <select id="ranking">
        <option value="recency" ${ranking === 'recency' ? 'selected' : ''}>records + recency</option>
        <option value="count" ${ranking === 'count' ? 'selected' : ''}>number of records</option>
      </select>
    </label>
    <ul>${fish}</ul>
    ${wb.kind === 'river' ? riverRecommendations(wb, wb.similar_rivers) : ''}`, remember);
  currentWaterbody = id;
}

async function showSpecies(key) {
  const s = await api(`species/${key}`);
  const most = Math.max(1, ...s.waterbodies.map((w) => w.n_records));
  highlight(Object.fromEntries(s.waterbodies.map((w) => [w.id, Math.log1p(w.n_records) / Math.log1p(most)])));

  const places = s.waterbodies.map((w) => `
    <li class="place" data-waterbody="${escape(w.id)}">
      <div>
        <div class="name">${escape(w.name)} ${w.tpwd_listed ? '<span class="tag">TPWD</span>' : ''}</div>
        <div class="stats">${w.kind} &middot; ${w.n_records ? `${w.n_records} records, ${lastSeen(w.last_date)}` : 'listed by TPWD only'}</div>
      </div>
    </li>`).join('');

  show(`
    ${s.photo ? photo(s.photo, 'photo') + `<p class="muted">${escape(s.photo_credit)}</p>` : ''}
    <h2>${escape(s.common || s.scientific)}</h2>
    <p class="sci">${escape(s.scientific)} &middot; ${escape(s.family)}</p>
    <p>${s.n_records} records in ${s.waterbodies.length} lakes and rivers.
      ${s.url ? `<a href="${escape(s.url)}" target="_blank">iNaturalist</a>` : ''}</p>
    <ul>${places}</ul>
    ${fishRecommendations(s, s.similar_species)}`);
  currentWaterbody = null;
}

function correctionNote(typed, used) {
  return used && used !== typed.toLowerCase().trim() ? `<p class="muted">Showing results for "${escape(used)}"</p>` : '';
}

async function searchNames(query) {
  const results = await api('search?q=' + encodeURIComponent(query));
  if (searchBox.value.trim() !== query) return; // a newer search is on its way

  const species = results.species.map((s) => `
    <li class="fish" data-species="${s.key}">
      <div class="no-photo"></div>
      <div><div class="name">${escape(s.common || s.scientific)}</div><div class="sci">${escape(s.scientific)}</div></div>
    </li>`).join('');
  const places = results.waterbodies.map((w) => `
    <li class="place" data-waterbody="${escape(w.id)}">
      <div><div class="name">${escape(w.name)}</div>
      <div class="stats">${w.kind} &middot; ${w.n_species} species</div></div>
    </li>`).join('');

  history.length = 0;
  const recommendations = results.recommendations;
  show(`
    <h2>Fish</h2>${species ? correctionNote(query, results.species_query) + `<ul>${species}</ul>` : '<p class="muted">No fish found.</p>'}
    ${recommendations.fish ? fishRecommendations(recommendations.fish.seed, recommendations.fish.items) : ''}
    <h2>Lakes and rivers</h2>${places ? `<ul>${places}</ul>` : '<p class="muted">No places found.</p>'}
    ${recommendations.rivers ? riverRecommendations(recommendations.rivers.seed, recommendations.rivers.items) : ''}`, false);
  currentWaterbody = null;
}

async function searchZip(query) {
  history.length = 0;
  show('<p class="muted">Looking up nearby rivers...</p>', false);
  const results = await api('nearby?zip_code=' + encodeURIComponent(query));
  if (searchBox.value.trim() !== query) return;

  const places = results.waterbodies.map((w) => `
    <li class="place" data-waterbody="${escape(w.id)}">
      <div><div class="name">${escape(w.name)}</div>
      <div class="stats">${w.distance_km.toFixed(1)} km away &middot; ${w.n_species} species</div>
      <div>${w.species.slice(0, 5).map((s) => escape(s.common || s.scientific)).join(', ')}</div></div>
    </li>`).join('');
  show(`<h2>Rivers near ${escape(results.zip_code)}</h2>
    <p class="muted">Approximate straight-line distances from the ZIP location to each river.
      Click a river for its full fish list.</p>
    ${places ? `<ul>${places}</ul>` : '<p class="muted">No rivers with fish data found.</p>'}`, false);
  highlight(Object.fromEntries(results.waterbodies.map((w) => [w.id, 1])));
  const bounds = L.latLngBounds([[results.lat, results.lon]]);
  results.waterbodies.forEach((w) => { if (layers[w.id]) bounds.extend(layers[w.id].getBounds()); });
  map.fitBounds(bounds, { maxZoom: 13 });
}

async function runSearch(query) {
  try {
    if (/^[0-9]{5}$/.test(query)) await searchZip(query);
    else await searchNames(query);
  } catch (error) {
    if (searchBox.value.trim() !== query) return;
    history.length = 0;
    show(`<p role="alert">${escape(error.message)}</p>`, false);
  }
}

let timer;
searchBox.addEventListener('input', () => {
  clearTimeout(timer);
  const query = searchBox.value.trim();
  if (query.length >= 2) timer = setTimeout(() => runSearch(query), 250);
});

panel.addEventListener('click', (e) => {
  if (e.target.closest('.back')) {
    const previous = history.pop();
    panel.innerHTML = previous.html;
    currentWaterbody = previous.waterbody;
    if (!history.length) panel.querySelector('.back')?.remove();
    return;
  }
  const fish = e.target.closest('[data-species]');
  const place = e.target.closest('[data-waterbody]');
  if (fish) showSpecies(fish.dataset.species);
  else if (place) showWaterbody(place.dataset.waterbody);
});

panel.addEventListener('mouseover', (e) => {
  const row = e.target.closest('[data-waterbody]');
  const layer = row && layers[row.dataset.waterbody];
  if (layer) layer.setStyle({ color: '#b8460b', weight: 6, opacity: 1 }).bringToFront();
});

panel.addEventListener('mouseout', (e) => {
  const row = e.target.closest('[data-waterbody]');
  if (row && layers[row.dataset.waterbody] && !row.contains(e.relatedTarget)) {
    layers[row.dataset.waterbody].setStyle(styleFor(row.dataset.waterbody));
  }
});

panel.addEventListener('change', (e) => {
  if (e.target.id === 'ranking') showWaterbody(currentWaterbody, e.target.value, false);
});

map.on('zoomend', () => {
  updateVisibility();
  restyle();
});

// a single click on empty map asks the server what water is there; a double click just zooms
let clickTimer;
map.on('click', (e) => {
  clearTimeout(clickTimer);
  clickTimer = setTimeout(() => locate(e.latlng), 250);
});
map.on('dblclick', () => clearTimeout(clickTimer));

async function locate(latlng) {
  const result = await api(`locate?lat=${latlng.lat.toFixed(5)}&lon=${latlng.lng.toFixed(5)}`);
  if (result.match) return showWaterbody(result.match.id);

  const content = document.createElement('div');
  content.className = 'nearby';
  content.innerHTML = result.nearby.length
    ? `<b>Nearby lakes and rivers</b><ul>${result.nearby.map((w) => `
        <li><a href="#" data-waterbody="${escape(w.id)}">${escape(w.name)}</a>
          ${(w.distance_m / 1000).toFixed(1)} km</li>`).join('')}</ul>`
    : 'No lake or river with fish records within 2 km.';
  content.addEventListener('click', (e) => {
    const link = e.target.closest('[data-waterbody]');
    if (!link) return;
    e.preventDefault();
    map.closePopup();
    showWaterbody(link.dataset.waterbody);
  });
  L.popup().setLatLng(latlng).setContent(content).openOn(map);
}

// refit the study region when the layout changes, unless the user has moved the map themselves
let userMoved = false;
['mousedown', 'wheel', 'touchstart', 'keydown'].forEach((type) => {
  map.getContainer().addEventListener(type, () => { userMoved = true; }, { passive: true });
});
new ResizeObserver(() => {
  map.invalidateSize();
  if (!userMoved && regionBounds) map.fitBounds(regionBounds);
}).observe(map.getContainer());

function tooltip(props) {
  return `${escape(props.name)}<br>${props.n_species} species &middot; ${props.n_records} records`;
}

api('map').then((data) => {
  const [west, south, east, north] = data.bbox;
  regionBounds = L.latLngBounds([south, west], [north, east]);
  regionOutline = L.rectangle(regionBounds, {
    color: outlineColor(), weight: 2, dashArray: '8 6', fill: false, interactive: false,
  }).addTo(map);
  if (!userMoved) map.fitBounds(regionBounds);

  waterLayer = L.geoJSON(data, {
    style: (feature) => baseStyle(feature.properties),
    bubblingMouseEvents: false,
    onEachFeature: (feature, layer) => {
      layers[feature.id] = layer;
      layer.bindTooltip(tooltip(feature.properties));
      layer.on('click', () => showWaterbody(feature.id));
      if (isSmallLake(feature.properties)) {
        dots[feature.id] = L.circleMarker(layer.getBounds().getCenter(), {
          radius: 4, color: '#1b5e8c', weight: 1, fillColor: '#4a90c2', fillOpacity: 0.9, bubblingMouseEvents: false,
        }).bindTooltip(tooltip(feature.properties)).on('click', () => showWaterbody(feature.id));
      }
    },
  }).addTo(map);
  updateVisibility();
});
