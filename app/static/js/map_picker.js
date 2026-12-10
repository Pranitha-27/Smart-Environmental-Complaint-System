/*
 * Leaflet map helper shared by the submit page and the complaint detail page.
 *
 * initEnvMap({mapId, latId, lngId, editable})
 *   - shows an OpenStreetMap map
 *   - syncs the marker position with two <input> fields (latitude/longitude)
 *   - when editable: the marker can be dragged and clicking the map moves it
 *   - if the Leaflet library could not load (no internet), it shows a hint
 *     instead; the coordinate inputs stay editable as a manual fallback.
 *
 * locateMe(handle)
 *   - browser GPS (navigator.geolocation) -> moves the marker
 *   - on any error it tells the user to drop the pin manually instead.
 */
'use strict';

function initEnvMap(opts) {
  var latEl = document.getElementById(opts.latId);
  var lngEl = document.getElementById(opts.lngId);
  var mapEl = document.getElementById(opts.mapId);
  if (!latEl || !lngEl || !mapEl) return null;

  var startLat = parseFloat(latEl.value) || 12.9716;   // Bengaluru default
  var startLng = parseFloat(lngEl.value) || 77.5946;

  if (typeof L === 'undefined') {                       // Leaflet failed to load
    mapEl.innerHTML = '<div class="map-fallback">Map could not be loaded ' +
      '(no internet?). You can still type coordinates manually.</div>';
    return null;
  }

  var map = L.map(opts.mapId, { scrollWheelZoom: false })
             .setView([startLat, startLng], 14);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
  }).addTo(map);

  // Custom pin: a plain coloured dot (no image files needed).
  var icon = L.divIcon({
    className: 'map-pin-wrap',
    html: '<div class="map-pin"></div>',
    iconSize: [18, 18],
    iconAnchor: [9, 9]
  });
  var marker = L.marker([startLat, startLng], { draggable: !!opts.editable, icon: icon })
                .addTo(map);

  function apply(lat, lng) {
    latEl.value = lat.toFixed(6);
    lngEl.value = lng.toFixed(6);
    if (typeof opts.onPin === 'function') opts.onPin(lat, lng);
  }
  apply(startLat, startLng);

  marker.on('dragend', function () {
    var p = marker.getLatLng();
    apply(p.lat, p.lng);
  });
  if (opts.editable) {
    map.on('click', function (e) {
      marker.setLatLng(e.latlng);
      apply(e.latlng.lat, e.latlng.lng);
    });
  }

  return {
    map: map,
    marker: marker,
    set: function (lat, lng) {
      map.setView([lat, lng], 15);
      marker.setLatLng([lat, lng]);
      apply(lat, lng);
    }
  };
}

function locateMe(handle) {
  if (!navigator.geolocation) {
    alert('Geolocation is not supported here. Please drag the pin on the map instead.');
    return;
  }
  var btn = document.getElementById('locate-btn');
  if (btn) { btn.disabled = true; btn.textContent = 'Locating…'; }
  navigator.geolocation.getCurrentPosition(
    function (pos) {
      if (handle) handle.set(pos.coords.latitude, pos.coords.longitude);
      if (btn) { btn.disabled = false; btn.textContent = '📍 Use my current location'; }
    },
    function (err) {
      alert('Could not get your GPS location (' + err.message +
            '). Please drop a pin on the map instead.');
      if (btn) { btn.disabled = false; btn.textContent = '📍 Use my current location'; }
    },
    { enableHighAccuracy: true, timeout: 10000 }
  );
}
