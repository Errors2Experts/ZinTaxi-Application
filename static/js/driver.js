/* Driver dashboard: status, GPS sharing (real or demo-simulated), live trip card, UPI QR. */
(function () {
  "use strict";
  var root = document.getElementById("driverRoot");
  var $ = function (id) { return document.getElementById(id); };
  var city = ZT_CONFIG.city;
  var map = ZT.map("map", { zoom: 14 });
  ZT.cityLayer(map, city);
  var S = { status: root.dataset.status, trips: [], taxi: null, pins: [], leg: null, legKey: null, legPts: null, seen: {}, gps: "real", watch: null,
    lastPost: 0, sim: null, simKey: null, pos: null, lastCompleted: null, cruiseTimer: 0 };
  var startPos = (root.dataset.lat && root.dataset.lng) ? [+root.dataset.lat, +root.dataset.lng] : [city.lat, city.lng];
  S.pos = startPos;
  S.taxi = new ZT.Taxi(map, { lat: startPos[0], lng: startPos[1], size: 38, label: "You", status: "available", z: 900 });
  S.taxi.root.classList.add("me");
  map.setView(startPos, 15);

  /* ---------------- status & vehicle ---------------- */
  function paintStatus() {
    document.querySelectorAll("#statusSeg button").forEach(function (b) { b.className = b.dataset.s === S.status ? "on " + b.dataset.s : ""; });
    S.taxi.setStatus(S.status === "offline" ? "offline" : S.status === "busy" ? "busy" : "available");
  }
  document.querySelectorAll("#statusSeg button").forEach(function (b) {
    b.onclick = function () {
      ZT.api("/api/v1/driver/status/", { method: "POST", body: { status: b.dataset.s } }).then(function (d) { S.status = d.status; paintStatus(); gpsRefresh(); })
        .catch(function (e) { ZT.toast(e.message, "error"); });
    };
  });
  paintStatus();
  var assocVeh = root.dataset.vehicle;
  $("vehSel").onchange = function () {
    ZT.api("/api/v1/driver/vehicle/", { method: "POST", body: { vehicle_id: this.value || null } }).then(function () {
      var w = $("vehWarn"); w.classList.toggle("hide", !$("vehSel").value);
      w.textContent = $("vehSel").value ? "⚠️ This is not your associated vehicle. Completing a trip with it starts the 10-day ID-block countdown." : "";
      ZT.toast("Vehicle updated");
    }).catch(function (e) { ZT.toast(e.message, "error"); });
  };


  /* ---------------- GPS: real or simulated ---------------- */
  function gpsLabel(txt, on) { $("gpsTxt").textContent = txt; $("gpsDot").classList.toggle("off", !on); }
  function post(lat, lng, heading, speed) {
    var now = Date.now(); if (now - S.lastPost < 2500) return; S.lastPost = now;
    ZT.api("/api/v1/driver/location/", { method: "POST", body: { lat: lat, lng: lng, heading: heading, speed: speed || 0 } }).then(function (r) {
      var chip = $("cityChip");
      if (r && r.inside_city != null) { chip.classList.remove("hide"); chip.innerHTML = "<span class='badge " + (r.inside_city ? "inside" : "outside") + "'>" + (r.inside_city ? "Inside the City" : "Outside the City") + "</span>"; }
    }).catch(function () {});
  }
  function stopReal() { if (S.watch != null) { navigator.geolocation.clearWatch(S.watch); S.watch = null; } }
  function stopSim() { if (S.sim) { S.sim.stop(); S.sim = null; } S.simKey = null; clearInterval(S.simTimer); S.simTimer = null; }
  function gpsRefresh() {
    stopReal(); stopSim();
    if (S.status === "offline") { gpsLabel("You are offline - location is not shared", false); return; }
    if (S.gps === "real") {
      if (!navigator.geolocation) { gpsLabel("GPS not available on this device", false); return; }
      gpsLabel("Waiting for GPS…", false);
      S.watch = navigator.geolocation.watchPosition(function (p) {
        var lat = p.coords.latitude, lng = p.coords.longitude, hd = p.coords.heading;
        S.pos = [lat, lng];
        S.taxi.moveTo(lat, lng, { duration: 2500, heading: hd != null && !isNaN(hd) ? hd : undefined });
        post(lat, lng, hd != null && !isNaN(hd) ? hd : null, (p.coords.speed || 0) * 3.6);
        gpsLabel("Sharing live GPS", true);
      }, function (err) { gpsLabel("GPS blocked - allow location, or use Demo GPS", false); }, { enableHighAccuracy: true, maximumAge: 2000, timeout: 15000 });
    } else {
      gpsLabel("Demo GPS - the taxi drives itself (6x speed)", true);
      S.simTimer = setInterval(simTick, 1000);
      simTick();
    }
  }
  document.querySelectorAll("#gpsSeg button").forEach(function (b) {
    b.onclick = function () { S.gps = b.dataset.g; document.querySelectorAll("#gpsSeg button").forEach(function (x) { x.classList.toggle("on", x === b); }); gpsRefresh(); };
  });

  function currentTrip() { return S.trips.filter(function (t) { return t.status !== "auto_assigned"; })[0]; }
  function simTick() {
    var t = currentTrip(), key, tgtFn;
    if (t && (t.status === "assigned" || t.status === "on_the_way")) { key = "pickup:" + t.id; tgtFn = function () { return ZT.fetchRoute(S.taxi.latlng(), [t.pickup.lat, t.pickup.lng]).then(function (r) { return r.points; }); }; }
    else if (t && t.status === "started") { key = "drop:" + t.id; tgtFn = function () { return Promise.resolve(t.route && t.route.length ? t.route : [S.taxi.latlng(), [t.drop.lat, t.drop.lng]]); }; }
    else if (t && t.status === "arrived") { key = "wait:" + t.id; }
    else { key = "cruise"; }
    if (key !== S.simKey) {
      if (S.sim) S.sim.stop(); S.sim = null; S.simKey = key;
      var run = function (pts) {
        if (S.simKey !== key) return;
        S.sim = ZT.runPath(S.taxi, pts, { speedKmh: 38, speedup: 6, onDone: function () { S.simKey = key + "-done"; if (key === "cruise") S.simKey = null; } });
      };
      if (tgtFn) tgtFn().then(run);
      else if (key === "cruise") {
        var c = S.taxi.latlng(), a = Math.random() * 6.28, r = 0.004 + Math.random() * 0.006;
        var tgt = [c[0] + Math.cos(a) * r, c[1] + Math.sin(a) * r];
        if (ZT_CONFIG.city && ZT.haversine(tgt, [city.lat, city.lng]) > city.radius_km) tgt = [city.lat, city.lng];
        run([c, tgt]);
      }
    }
    var p = S.taxi.latlng(); S.pos = p;
    post(p[0], p[1], S.taxi.heading % 360 < 0 ? S.taxi.heading % 360 + 360 : S.taxi.heading % 360, 38);
  }

  /* ---------------- trips ---------------- */
  var NEXT = { assigned: ["on_the_way", "🚗 Start - on the way"], on_the_way: ["arrived", "📍 I have arrived"], arrived: ["started", "▶ Start trip"], started: ["completed", "🏁 Complete trip"] };
  function money(n) { return ZT.fmtMoney(n); }
  function cardHtml(t) {
    var h = "";
    if (t.status === "auto_assigned") {
      h += '<div class="req-card" style="margin-bottom:14px"><div class="row"><b class="grow" style="font-size:1.1rem">🔔 New trip request</b><span class="badge warn" id="cd-' + t.id + '"></span></div>';
    } else h += '<div class="trip-card"><div class="row"><b class="grow">' + t.code + '</b><span class="badge b-' + t.status + '">' + t.status_label + "</span></div>";
    h += '<div class="route-line" style="margin:12px 0"><span class="p"></span><div><b>' + t.pickup.address + '</b></div><span class="p d"></span><div>' + t.drop.address + "</div></div>";
    h += '<div class="row small muted wrap"><span>👤 ' + t.customer.name + '</span><span>' + t.distance_km + ' km</span><span>' + t.trip_type_label + " · " + t.passengers + ' pax</span><span class="grow"></span><b style="color:var(--ink);font-size:1.1rem">' + money(t.final_fare != null ? t.final_fare : t.estimated_fare) + "</b></div>";
    if (t.notes) h += '<p class="small" style="background:#f6f7f9;padding:8px 10px;border-radius:10px">📝 ' + t.notes + "</p>";
    h += '<div class="row wrap" style="margin-top:12px">';
    if (t.status === "auto_assigned") h += '<button class="btn green grow" data-a="accept" data-id="' + t.id + '">✅ Accept</button><button class="btn red" data-a="decline" data-id="' + t.id + '">Decline</button>';
    else {
      if (NEXT[t.status]) h += '<button class="btn grow lg" data-a="advance" data-id="' + t.id + '"' + (t.status === "arrived" && t.wait_status === "requested" ? " disabled" : "") + ">" + NEXT[t.status][1] + "</button>";
      if (t.status === "assigned") h += '<button class="btn red" data-a="decline" data-id="' + t.id + '">Decline</button>';
      if (t.customer.phone) h += '<a class="btn dark" href="tel:' + t.customer.phone + '">📞</a>';
    }
    h += "</div>";
    if (t.status === "arrived") {
      var ws = t.wait_status, tm = t.wait_terms || {};
      h += '<div class="waitbox ' + (ws || "none") + '"><div class="row small"><span>⏱ Customer late?</span><span class="grow"></span>';
      if (ws === "requested") h += '<span class="badge warn">⏳ Waiting for customer to accept…</span>';
      else if (ws === "accepted") h += '<span class="badge ok">✅ Customer accepted · ' + t.waiting_minutes + " min</span>";
      else h += '<button class="btn sm ghost" data-a="wait_request" data-id="' + t.id + '">Ask waiting charge</button>';
      h += "</div>";
      if (ws === "declined") h += '<p class="small muted" style="margin:6px 0 0">Customer declined the waiting charge. You can still start the ride when they arrive.</p>';
      else if (!ws) h += '<p class="small muted" style="margin:6px 0 0">₹' + (tm.rate_per_hour || 0) + "/hour after " + (tm.free_minutes || 0) + " free min. The customer must tap OK before you start.</p>";
      h += "</div>";
    }
    if (t.status === "started" && t.waiting_minutes > 0) h += '<p class="small muted" style="margin:10px 0 0">⏱ Waiting charged: ' + t.waiting_minutes + " min</p>";
    return h + "</div>";
  }
  function renderTrips(trips, recent) {
    var el = $("current");
    if (!trips.length) el.innerHTML = '<div class="card empty"><div class="big">' + (S.status === "available" ? "🟢" : "🚕") + "</div><b>" + (S.status === "available" ? "You are online" : S.status === "offline" ? "You are offline" : "You are busy") + "</b><br>" + (S.status === "available" ? "Waiting for the next booking…" : "Switch to Available to receive trips.") + "</div>";
    else el.innerHTML = trips.map(cardHtml).join("");
    el.querySelectorAll("button[data-a]").forEach(function (b) { b.onclick = function () { act(b.dataset.id, b.dataset.a, b); }; });
    trips.forEach(function (t) { if (t.status === "auto_assigned" && !S.seen[t.id]) { S.seen[t.id] = 1; ZT.beep(); ZT.toast("New trip request " + t.code); if (navigator.vibrate) navigator.vibrate([200, 100, 200]); } });
    var r = $("recent");
    r.innerHTML = recent.length ? recent.map(function (t) {
      return '<div class="row" style="padding:8px 0;border-bottom:1px solid var(--line)"><div class="grow"><b>' + t.code + '</b><br><span class="small muted">' + t.pickup.address.slice(0, 28) + " → " + t.drop.address.slice(0, 22) + "</span></div><b>" + money(t.final_fare || t.estimated_fare) + '</b>' + (t.payment_status === "paid" ? '<span class="badge ok" style="margin-left:8px">' + (t.payment_method === "cod" ? "Cash" : "UPI") + "</span>" : '<button class="btn sm" style="margin-left:8px" data-qr="' + t.id + '">Collect</button>') + "</div>";
    }).join("") : "No completed trips yet.";
    r.querySelectorAll("button[data-qr]").forEach(function (b) { b.onclick = function () { ZT.showQR(b.dataset.qr); }; });
  }
  function tickCountdown() {
    S.trips.forEach(function (t) {
      var el = $("cd-" + t.id); if (!el || !t.deadline) return;
      var s = Math.max(0, Math.round((new Date(t.deadline) - Date.now()) / 1000));
      el.textContent = "⏳ " + Math.floor(s / 60) + ":" + ("0" + (s % 60)).slice(-2);
    });
  }
  setInterval(tickCountdown, 500);

  function act(id, a, btn) {
    btn.disabled = true;
    ZT.api("/api/v1/driver/trips/" + id + "/" + a + "/", { method: "POST" }).then(function (t) {
      if (a === "advance" && t.status === "completed") { ZT.confetti(); ZT.showQR(t.id); }
      if (a === "decline") ZT.toast("Trip returned to the Admin");
      poll(true);
    }).catch(function (e) { ZT.toast(e.message, "error"); btn.disabled = false; });
  }

  function drawMap(trips) {
    var t = currentTrip() || trips[0];
    var key = t ? t.id + ":" + t.status : "";
    if (key === S.mapKey) { if (S.leg && S.legPts) S.leg.set(ZT.trimRoute(S.legPts, S.taxi.latlng()), false); return; }
    S.mapKey = key;
    S.pins.forEach(function (p) { map.removeLayer(p); }); S.pins = [];
    if (S.leg) { S.leg.remove(); S.leg = null; } S.legPts = null;
    if (!t) return;
    S.pins.push(ZT.pin(map, t.pickup.lat, t.pickup.lng, { type: "pickup", label: "Pickup" }), ZT.pin(map, t.drop.lat, t.drop.lng, { type: "drop", label: "Drop" }));
    var tgt = t.status === "started" ? [t.drop.lat, t.drop.lng] : [t.pickup.lat, t.pickup.lng];
    var p0 = t.status === "started" ? Promise.resolve({ points: t.route && t.route.length ? t.route : [S.taxi.latlng(), tgt] }) : ZT.fetchRoute(S.taxi.latlng(), tgt);
    p0.then(function (r) {
      if (S.mapKey !== key) return;
      S.legPts = r.points; S.leg = ZT.animateRoute(map, ZT.trimRoute(r.points, S.taxi.latlng()), {});
      map.flyToBounds(L.latLngBounds([S.taxi.latlng(), tgt]).pad(0.5), { duration: 1, maxZoom: 16 });
    });
  }

  function poll(once) {
    ZT.api("/api/v1/driver/trips/").then(function (r) {
      S.trips = r.current; S.status = r.driver.status; paintStatus();
      renderTrips(r.current, r.recent); drawMap(r.current); tickCountdown();
    }).catch(function (e) { if (e.status === 403) location.href = "/accounts/login/"; })
      .then(function () { if (once !== true) setTimeout(poll, ZT.live && ZT.live.open ? 10000 : 3000); });
  }
  // a new trip request / assignment arrives over the WebSocket: show it immediately
  document.addEventListener("zt:notification", function () { poll(true); });
  poll();
  gpsRefresh();
})();
