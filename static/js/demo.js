/* Public live demo - a full ride, simulated entirely in the browser. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var city = ZT_CONFIG.city, C = [city.lat, city.lng];
  var map = ZT.map("map", { zoom: 14 });
  ZT.cityLayer(map, city);
  map.setView(C, 14);
  var speed = 1, running = false, run = 0;
  var ambient = [], layers = [];
  var NAMES = ["Murugan", "Selvam", "Karthik", "Ravi", "Anand", "Prakash"];

  function off(dLat, dLng) { return [C[0] + dLat, C[1] + dLng]; }
  function curve(a, b, n) {  // gentle bezier so straight-line fallbacks still look like a street route
    var mid = [(a[0] + b[0]) / 2 + (b[1] - a[1]) * 0.18, (a[1] + b[1]) / 2 - (b[0] - a[0]) * 0.18], pts = [];
    for (var i = 0; i <= (n || 40); i++) { var t = i / (n || 40); pts.push([(1 - t) * (1 - t) * a[0] + 2 * (1 - t) * t * mid[0] + t * t * b[0], (1 - t) * (1 - t) * a[1] + 2 * (1 - t) * t * mid[1] + t * t * b[1]]); }
    return pts;
  }
  function road(a, b) { return ZT.fetchRoute(a, b).then(function (r) { return r.road ? r.points : curve(a, b); }); }
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms / speed); }); }
  function km(pts) { var s = 0; for (var i = 1; i < pts.length; i++) s += ZT.haversine(pts[i - 1], pts[i]); return s; }

  /* ---- ambient taxis cruising around ---- */
  function cruise(t) {
    if (t.locked) return;
    var p = t.latlng(), a = Math.random() * 6.28, r = 0.006 + Math.random() * 0.012;
    var tgt = [p[0] + Math.cos(a) * r, p[1] + Math.sin(a) * r];
    if (ZT.haversine(tgt, C) > city.radius_km * 0.8) tgt = off((Math.random() - 0.5) * 0.04, (Math.random() - 0.5) * 0.04);
    t.ctl = ZT.runPath(t, curve(p, tgt, 24), { speedKmh: 24, speedup: speed, onDone: function () { cruise(t); } });
  }
  function spawn() {
    ambient.forEach(function (t) { t.remove(); }); ambient = [];
    for (var i = 0; i < 6; i++) {
      var p = off((Math.random() - 0.5) * 0.045, (Math.random() - 0.5) * 0.05);
      var t = new ZT.Taxi(map, { lat: p[0], lng: p[1], heading: Math.random() * 360, size: 30, status: "available", label: NAMES[i], interactive: false });
      ambient.push(t); cruise(t);
    }
  }
  $("spd").querySelectorAll("button").forEach(function (b) {
    b.onclick = function () { speed = +b.dataset.s; $("spd").querySelectorAll("button").forEach(function (x) { x.classList.toggle("on", x === b); }); ambient.forEach(function (t) { if (t.ctl) t.ctl.speed = 24 * speed; }); if (window.__ctl) window.__ctl.speed = window.__base * speed; };
  });

  /* ---- UI helpers ---- */
  function setStep(i) {
    document.querySelectorAll(".step").forEach(function (el) { var k = +el.dataset.i; el.classList.toggle("done", k < i || i === 5); el.classList.toggle("now", k === i && i < 5); });
    $("stepFill").style.width = Math.min(i, 4) / 4 * 90 + "%";
  }
  function status(t, sub) { $("hudStatus").textContent = t; if (sub) $("hudSub").textContent = sub; }
  function prog(pct, lbl) { $("progWrap").classList.remove("hide"); $("progBar").style.width = pct + "%"; $("progPct").textContent = Math.round(pct) + "%"; if (lbl) $("progLbl").textContent = lbl; }
  function fare(dist) {
    var inside = dist * 0.85, outside = dist * 0.15, rows = [["Distance inside city", inside.toFixed(1) + " km × ₹23", inside * 23], ["Distance outside city", outside.toFixed(1) + " km × ₹13", outside * 13]], sub = rows[0][2] + rows[1][2], conv = 10, gst = (sub + conv) * 0.05;
    rows.push(["Convenience fee", "", conv], ["GST (5%)", "", gst]);
    var h = rows.map(function (r, i) { return "<tr class='row-in' style='animation-delay:" + i * 90 + "ms'><td>" + r[0] + (r[1] ? "<span class='d'>" + r[1] + "</span>" : "") + "</td><td>₹" + r[2].toFixed(0) + "</td></tr>"; }).join("");
    h += "<tr class='total'><td>Total</td><td id='tot'>₹0</td></tr>";
    $("fareT").innerHTML = h; $("fareCard").classList.remove("hide"); ZT.countUp($("tot"), sub + conv + gst, { prefix: "₹" });
    return sub + conv + gst;
  }
  function clear() {
    layers.forEach(function (l) { if (l.remove) l.remove(); else map.removeLayer(l); }); layers = [];
    ["driverCard", "fareCard", "progWrap", "etaHud", "cityHud"].forEach(function (id) { $(id).classList.add("hide"); });
    setStep(-1); status("Taxis nearby", "Simulated live data"); $("go").disabled = false; $("go").textContent = "▶ Book demo ride";
  }

  /* drive a taxi along pts with callbacks, honouring speed */
  function drive(t, pts, kmh, onProg) {
    return new Promise(function (res) {
      var base = kmh * 6; window.__base = base;
      var ctl = ZT.runPath(t, pts, { speedKmh: kmh, speedup: 6 * speed, onProgress: onProg, onDone: res });
      window.__ctl = ctl; window.__base = kmh * 6;
    });
  }

  /* ---- the ride ---- */
  function ride() {
    if (running) return; running = true; var my = ++run; $("go").disabled = true; $("go").textContent = "Running…";
    clear();
    var A = off(0.010, -0.016), B = off(-0.018, 0.022), alive = function () { return my === run; };
    layers.push(ZT.pin(map, A[0], A[1], { type: "pickup", label: "Pickup" }), ZT.pin(map, B[0], B[1], { type: "drop", label: "Drop" }));
    map.flyToBounds(L.latLngBounds([A, B]).pad(0.7), { duration: 1.2 });
    var tripRoute, d, driver;
    status("Booking placed", "Calculating fare…"); setStep(0);
    road(A, B).then(function (pts) {
      if (!alive()) return; tripRoute = pts;
      var base = L.polyline(pts, { color: "#14171c", weight: 5, opacity: 0.22, interactive: false }).addTo(map); layers.push(base);
      d = km(pts); $("dist").textContent = d.toFixed(1) + " km"; fare(d);
      return wait(1800);
    }).then(function () {
      if (!alive()) return; status("Finding your driver…", "Matching nearest taxi"); setStep(0);
      var radar = ZT.radar(map, A[0], A[1]); layers.push(radar);
      return wait(3200).then(function () { map.removeLayer(radar); });
    }).then(function () {
      if (!alive()) return;
      // nearest ambient taxi wins
      ambient.sort(function (x, y) { return ZT.haversine(x.latlng(), A) - ZT.haversine(y.latlng(), A); });
      driver = ambient[0]; driver.locked = true; if (driver.ctl) driver.ctl.stop(); driver.setLabel("Murugan"); driver.setStatus("busy"); driver.root.classList.add("me");
      layers.push(L.polyline([driver.latlng(), A], { color: "#14171c", weight: 2, dashArray: "3 8", opacity: 0.6, interactive: false }).addTo(map));
      $("driverCard").classList.remove("hide"); status("Driver found!", "Murugan · TN57AB1001"); setStep(1); ZT.beep && 0;
      map.flyToBounds(L.latLngBounds([driver.latlng(), A]).pad(0.6), { duration: 1.2 });
      return wait(1800);
    }).then(function () {
      if (!alive()) return; return road(driver.latlng(), A);
    }).then(function (leg) {
      if (!alive()) return;
      layers.forEach(function (l) { if (l.setStyle && l.options.dashArray === "3 8") map.removeLayer(l); });
      var line = ZT.animateRoute(map, leg, {}); layers.push(line);
      status("Driver on the way", "Live location"); setStep(2); $("etaHud").classList.remove("hide"); $("cityHud").classList.remove("hide");
      var total = km(leg);
      return drive(driver, leg, 36, function (f, pos) {
        if (!alive()) { return; }
        line.set(ZT.trimRoute(leg, pos), false);
        $("etaMin").textContent = Math.max(1, Math.ceil(total * (1 - f) / 30 * 60)); prog(f * 100, "Driver to pickup");
      });
    }).then(function () {
      if (!alive()) return; status("Driver arrived", "Waiting for passenger"); $("etaMin").textContent = 0; setStep(3);
      layers.forEach(function (l) { if (l.line) l.remove(); }); layers = layers.filter(function (l) { return !l.line; });
      return wait(2200);
    }).then(function () {
      if (!alive()) return;
      var line = ZT.animateRoute(map, tripRoute, {}); layers.push(line);
      status("Trip in progress", "Heading to drop"); $("fareTitle").textContent = "Fare (running)";
      map.flyToBounds(L.latLngBounds(tripRoute).pad(0.4), { duration: 1 });
      return drive(driver, tripRoute, 40, function (f, pos) { if (!alive()) return; line.set(ZT.trimRoute(tripRoute, pos), false); prog(f * 100, "Trip progress"); $("etaMin").textContent = Math.max(1, Math.ceil(d * (1 - f) / 30 * 60)); });
    }).then(function () {
      if (!alive()) return; setStep(5); status("Trip completed 🎉", "Pay via UPI QR"); $("fareTitle").textContent = "Final fare"; prog(100, "Done"); $("etaHud").classList.add("hide");
      layers.forEach(function (l) { if (l.line) l.remove(); }); ZT.confetti();
      driver.locked = false; driver.setStatus("available"); driver.setLabel("Murugan"); cruise(driver);
      $("go").disabled = false; $("go").textContent = "↻ Ride again"; running = false;
    });
  }
  $("go").onclick = ride;
  $("reset").onclick = function () { run++; running = false; if (window.__ctl) window.__ctl.stop(); clear(); spawn(); map.setView(C, 14); };
  spawn(); setStep(-1);
})();
