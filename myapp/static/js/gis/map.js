// Basic Leaflet map initialization for AgriSathi GIS page
// Requires: MAP_CONFIG object defined in template (defaultLat/defaultLng/defaultZoom/endpoints)

(function () {
  // guard
  if (typeof L === 'undefined') {
    console.warn('Leaflet is not loaded — map cannot be initialized');
    return;
  }

  const lat = parseFloat(MAP_CONFIG.defaultLat || 25.4670);
  const lng = parseFloat(MAP_CONFIG.defaultLng || 91.3662);
  const zoom = parseInt(MAP_CONFIG.defaultZoom || 8, 10);

  const map = L.map('map', { zoomControl: true }).setView([lat, lng], zoom);

  const osm = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; OpenStreetMap contributors',
    maxZoom: 19
  });

  const satellite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
    attribution: 'Tiles &copy; Esri',
    maxZoom: 19
  });

  // Default base layer
  osm.addTo(map);
  let currentBase = osm;

  // overlays as empty groups so they can be toggled
  const rainfallLayer = L.layerGroup().addTo(map); // placeholder for future heat / rainfall overlay
  const soilLayer = L.layerGroup();
  const slopeLayer = L.layerGroup();
  const marketLayer = L.layerGroup();

  // Setup event listeners to wire inputs from template
  function byId(id) { return document.getElementById(id); }

  // base layer radio controls
  document.querySelectorAll('.base-layer').forEach((el) => {
    el.addEventListener('change', (e) => {
      if (!e.target.checked) return;
      const val = e.target.value;
      try {
        map.removeLayer(currentBase);
      } catch (err) {}
      if (val === 'osm') {
        currentBase = osm; osm.addTo(map);
      } else if (val === 'satellite') {
        currentBase = satellite; satellite.addTo(map);
      }
    });
  });

  // overlay checkboxes
  function toggleOverlay(id, layer) {
    const el = byId(id);
    if (!el) return;
    el.addEventListener('change', (e) => {
      if (e.target.checked) map.addLayer(layer); else map.removeLayer(layer);
    });
  }

  toggleOverlay('rainfall-layer', rainfallLayer);
  toggleOverlay('soil-layer', soilLayer);
  toggleOverlay('slope-layer', slopeLayer);
  toggleOverlay('market-layer', marketLayer);

  // map click shows lat/lng in info panel
  map.on('click', function (e) {
    const info = byId('location-info');
    if (info) {
      info.textContent = `Lat: ${e.latlng.lat.toFixed(4)}, Lon: ${e.latlng.lng.toFixed(4)}`;
    }
  });

  // if endpoints present, you can wire up overlays here (e.g., fetch heatmap points)
  async function loadMarketsIfNeeded() {
    if (!MAP_CONFIG.endpoints || !MAP_CONFIG.endpoints.markets) return;
    try {
      const res = await fetch(MAP_CONFIG.endpoints.markets + '?format=json');
      if (!res.ok) return;
      const data = await res.json();
      // expect data as array of {lat, lon, crop, price}
      (data || []).forEach(it => {
        try {
          const m = L.circleMarker([it.lat, it.lon], { radius: 6, fillColor: '#2c8c34', fillOpacity: 0.9, color: '#fff', weight: 1 });
          m.bindTooltip(`${it.crop}: ${it.price}`);
          marketLayer.addLayer(m);
        } catch (e) {}
      });
    } catch (e) {
      // ignore
    }
  }

  // attempt to load markets overlay (non-blocking)
  loadMarketsIfNeeded();

  // CRITICAL FIX: Force map to recalculate size immediately after load
  setTimeout(() => {
    map.invalidateSize(true);
  }, 100);

  // handle resize to ensure map shows properly when container becomes visible
  function tryInvalidate() { 
    setTimeout(() => map.invalidateSize(true), 300); 
  }
  window.addEventListener('resize', tryInvalidate);
  document.addEventListener('visibilitychange', tryInvalidate);

})();
