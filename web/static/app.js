const map = L.map('map', { preferCanvas: true }).setView([30.45, -97.1], 8);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 18,
  attribution: '&copy; OpenStreetMap contributors',
}).addTo(map);

const panel = document.getElementById('panel');
const searchBox = document.getElementById('search');
const layers = {};
let selected = new Map();
let currentWaterbody = null;
const history = [];

function baseStyle(props) {
  const faint = props.n_records < 5;
  return props.kind === 'lake'
    ? { color: '#1b5e8c', weight: 1, opacity: faint ? 0.5 : 1, fillColor: '#4a90c2', fillOpacity: faint ? 0.2 : 0.5 }
    : { color: '#3d8fd1', weight: 2, opacity: faint ? 0.4 : 0.85 };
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

function restyle() {
  Object.keys(layers).forEach((id) => layers[id].setStyle(styleFor(id)));
}

function escape(text) {
  const div = document.createElement('div');
  div.textContent = text ?? '';
  return div.innerHTML;
}

async function api(path) {
  const response = await fetch('/api/' + path);
  if (!response.ok) throw new Error(response.statusText);
  return response.json();
}

function show(html, remember = true) {
  if (remember && panel.innerHTML) history.push(panel.innerHTML);
  panel.innerHTML = (history.length ? '<button class="back">&larr; Back</button>' : '') + html;
  panel.scrollTop = 0;
}

function highlight(strengths) {
  selected = new Map(Object.entries(strengths).filter(([id]) => layers[id]));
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

async function showWaterbody(id, ranking = 'recency', remember = true) {
  const wb = await api(`waterbodies/${encodeURIComponent(id)}?ranking=${ranking}`);
  highlight({ [id]: 1 });
  frame(layers[id].getBounds());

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
    <ul>${fish}</ul>`, remember);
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
    <ul>${places}</ul>`);
}

function correctionNote(typed, used) {
  return used && used !== typed.toLowerCase().trim() ? `<p class="muted">Showing results for "${escape(used)}"</p>` : '';
}

async function runSearch(query) {
  const results = await api('search?q=' + encodeURIComponent(query));
  if (searchBox.value !== query) return; // a newer search is on its way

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
  show(`
    <h2>Fish</h2>${species ? correctionNote(query, results.species_query) + `<ul>${species}</ul>` : '<p class="muted">No fish found.</p>'}
    <h2>Lakes and rivers</h2>${places ? `<ul>${places}</ul>` : '<p class="muted">No places found.</p>'}`, false);
}

let timer;
searchBox.addEventListener('input', () => {
  clearTimeout(timer);
  const query = searchBox.value.trim();
  if (query.length >= 2) timer = setTimeout(() => runSearch(searchBox.value), 250);
});

panel.addEventListener('click', (e) => {
  if (e.target.closest('.back')) {
    panel.innerHTML = history.pop();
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

api('map').then((data) => {
  L.geoJSON(data, {
    style: (feature) => baseStyle(feature.properties),
    onEachFeature: (feature, layer) => {
      layers[feature.id] = layer;
      const { name, n_species, n_records } = feature.properties;
      layer.bindTooltip(`${escape(name)}<br>${n_species} species &middot; ${n_records} records`);
      layer.on('click', () => showWaterbody(feature.id));
    },
  }).addTo(map);
});
