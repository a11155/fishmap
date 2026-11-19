const map = L.map('map').setView([30.45, -97.1], 8);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
  maxZoom: 18,
  attribution: '&copy; OpenStreetMap contributors',
}).addTo(map);

const panel = document.getElementById('panel');
const searchBox = document.getElementById('search');
const layers = {};
let highlighted = [];
let currentWaterbody = null;
const history = [];

const baseStyle = (feature) => feature.properties.kind === 'lake'
  ? { color: '#1b5e8c', weight: 1, fillColor: '#4a90c2', fillOpacity: 0.5 }
  : { color: '#3d8fd1', weight: 2, opacity: 0.8 };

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

function highlight(ids) {
  highlighted.forEach((id) => layers[id]?.setStyle(baseStyle(layers[id].feature)));
  highlighted = ids.filter((id) => layers[id]);
  highlighted.forEach((id) => layers[id].setStyle({ color: '#e07b00', fillColor: '#f5a623', weight: 3 }));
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
  highlight([id]);
  if (layers[id]) map.fitBounds(layers[id].getBounds(), { maxZoom: 13 });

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
  highlight(s.waterbodies.map((w) => w.id));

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
  highlight(results.waterbodies.map((w) => w.id));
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

panel.addEventListener('change', (e) => {
  if (e.target.id === 'ranking') showWaterbody(currentWaterbody, e.target.value, false);
});

api('map').then((data) => {
  L.geoJSON(data, {
    style: baseStyle,
    onEachFeature: (feature, layer) => {
      layers[feature.id] = layer;
      layer.bindTooltip(`${feature.properties.name} (${feature.properties.n_species} species)`);
      layer.on('click', () => showWaterbody(feature.id));
    },
  }).addTo(map);
});
