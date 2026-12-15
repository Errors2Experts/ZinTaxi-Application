/* Admin > Configuration: tabs + city boundary picker. */
(function () {
  "use strict";
  var tabs = document.querySelectorAll("#tabs button"), map = null;
  function show(t) {
    tabs.forEach(function (b) { b.classList.toggle("on", b.dataset.t === t); });
    document.querySelectorAll(".pane").forEach(function (p) { p.hidden = p.id !== "p-" + t; });
    document.getElementById("oi01").classList.toggle("hide", t !== "fares");
    if (t === "city") initMap();
  }
  tabs.forEach(function (b) { b.onclick = function () { show(b.dataset.t); }; });
  function initMap() {
    if (map) { setTimeout(function () { map.invalidateSize(); }, 50); return; }
    var c = ZT_CONFIG.city, f = function (n) { return document.getElementById("id_" + n); };
    map = ZT.map("map", { center: [c.lat, c.lng], zoom: 12 });
    var circle = L.circle([c.lat, c.lng], { radius: c.radius_km * 1000, color: "#d99a00", weight: 2, dashArray: "8 8", fillColor: "#FFC400", fillOpacity: 0.12, className: "zt-city" }).addTo(map);
    var pin = ZT.pin(map, c.lat, c.lng, { type: "pickup", label: "Centre" });
    function sync() { var lat = +f("center_lat").value, lng = +f("center_lng").value, r = +f("radius_km").value || 1; circle.setLatLng([lat, lng]).setRadius(r * 1000); pin.setLatLng([lat, lng]); }
    map.on("click", function (e) { f("center_lat").value = e.latlng.lat.toFixed(6); f("center_lng").value = e.latlng.lng.toFixed(6); sync(); });
    ["center_lat", "center_lng", "radius_km"].forEach(function (n) { f(n).addEventListener("input", sync); });
    map.fitBounds(circle.getBounds());
  }
  if (document.getElementById("p-city") && !document.getElementById("p-city").hidden) initMap();
})();
