/* Admin live fleet map: all drivers gliding in real time, city boundary, Inside/Outside status, active trip lines. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var compact = window.ZT_LIVE && ZT_LIVE.compact;
  var city = ZT_CONFIG.city;
  var map = ZT.map("map", { zoom: compact ? 12 : 13 });
  ZT.cityLayer(map, city);
  map.fitBounds(L.latLng(city.lat, city.lng).toBounds(city.radius_km * 2100));
  var cars = {}, lines = {}, firstFit = true;
  var COLOR = { available: "#1fa971", busy: "#ff7a1a", offline: "#9aa3af" };

  function popup(d) {
    return "<b>" + d.name + "</b><br>" + (d.vehicle_in_use || "no vehicle") + "<br><span class='badge " + (d.inside_city ? "inside" : "outside") + "'>" + d.city_label + "</span>" +
      (d.trip ? "<br>Trip <b>" + d.trip.code + "</b> · " + d.trip.status_label + " <a href='/manage/bookings/" + d.trip.id + "/'>open</a>" : "") + "<br><small>" + d.status + " · " + Math.round(d.speed || 0) + " km/h</small>";
  }
  function render(r) {
    var seen = {}, n = 0, counts = { available: 0, busy: 0, offline: 0 };
    r.drivers.forEach(function (d) {
      counts[d.status] = (counts[d.status] || 0) + 1;
      if (d.lat == null || d.is_blocked) return;
      seen[d.id] = 1; n++;
      var c = cars[d.id], st = d.status;
      if (!c) { c = cars[d.id] = new ZT.Taxi(map, { lat: d.lat, lng: d.lng, heading: d.heading, size: compact ? 28 : 32, status: st, label: d.name.split(" ")[0], pulse: st !== "offline" });
        c.on("click", function () { c.marker.bindPopup(popup(c.data)).openPopup(); }); }
      else c.moveTo(d.lat, d.lng, { duration: 3000, heading: d.heading });
      c.setStatus(st); c.data = d;
      if (c.marker.getPopup()) c.marker.setPopupContent(popup(d));
      // active trip line pickup -> drop
      if (d.trip) {
        if (!lines[d.id]) lines[d.id] = L.polyline([d.trip.pickup, d.trip.drop], { color: "#14171c", weight: 3, opacity: 0.45, dashArray: "4 8", interactive: false }).addTo(map);
      } else if (lines[d.id]) { map.removeLayer(lines[d.id]); delete lines[d.id]; }
    });
    Object.keys(cars).forEach(function (id) { if (!seen[id]) { cars[id].remove(); delete cars[id]; if (lines[id]) { map.removeLayer(lines[id]); delete lines[id]; } } });
    var hc = $("hudCount"); if (hc) hc.textContent = compact ? n + " drivers live" : n;
    var q = $("queueHud"); if (q) { q.classList.toggle("hide", !r.queue); $("queueTxt").innerHTML = "⚠️ <b>" + r.queue + "</b> booking" + (r.queue > 1 ? "s" : "") + " waiting for assignment"; }
    var list = $("drvList");
    if (list) {
      list.innerHTML = r.drivers.map(function (d) {
        return "<div class='drv-row' data-id='" + d.id + "'><span class='avatar' style='background:" + COLOR[d.status] + ";color:#fff'>" + d.name.charAt(0) + "</span><div class='grow'><div class='nm'>" + d.name + "</div><small>" + (d.vehicle_in_use || "-") + (d.trip ? " · " + d.trip.code : "") + "</small></div><div class='right'><span class='badge b-" + d.status + "'>" + d.status + "</span><br>" +
          (d.inside_city == null ? "" : "<span class='badge " + (d.inside_city ? "inside" : "outside") + "' style='margin-top:3px'>" + (d.inside_city ? "Inside" : "Outside") + "</span>") + "</div></div>";
      }).join("");
      list.querySelectorAll(".drv-row").forEach(function (el) { el.onclick = function () { var c = cars[el.dataset.id]; if (c) { map.flyTo(c.latlng(), 16, { duration: 0.9 }); c.marker.bindPopup(popup(c.data)).openPopup(); } }; });
    }
  }
  function poll() {
    ZT.api("/api/v1/admin/live/").then(render).catch(function () {}).then(function () { setTimeout(poll, 3000); });
  }
  poll();
})();
