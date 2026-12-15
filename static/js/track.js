/* Live trip tracking (Customer own trip / Admin any trip).
 * Polls /api/v1/bookings/<id>/track/ every 3 s and animates: radar while finding a driver, the taxi gliding
 * towards the pickup then the drop, an animated route that shrinks as the car advances, ETA, progress, stepper. */
(function () {
  "use strict";
  var root = document.getElementById("trackRoot");
  if (!root) return;
  var ID = root.dataset.id, ROLE = root.dataset.role;
  var $ = function (id) { return document.getElementById(id); };
  var map = ZT.map("map", { zoom: 14 });
  ZT.cityLayer(map, ZT_CONFIG.city);

  var S = { pins: false, base: null, taxi: null, leg: null, legPts: null, legKey: null, radar: null, nearby: {}, startDist: null,
    lastStatus: null, done: false, fitted: false, routeKm: 0, routePts: [] };
  var RANK = { assigned: 0, on_the_way: 1, arrived: 2, started: 3, completed: 4 };

  function setStepper(status) {
    var reached = status in RANK ? RANK[status] : -1;
    document.querySelectorAll(".step").forEach(function (el) {
      var i = +el.dataset.i;
      el.classList.toggle("done", i < reached || status === "completed");
      el.classList.toggle("now", status !== "completed" && status !== "cancelled" && (i === reached || (status === "auto_assigned" && i === 0)));
    });
    $("stepFill").style.width = (Math.max(0, status === "completed" ? 4 : reached) / 4) * (100 - 10) + "%";
  }

  function renderFare(b) {
    var f = b.fare || {}, items = f.items || [];
    var h = items.map(function (i) {
      return "<tr class='" + (i.amount < 0 ? "neg" : "") + "'><td>" + i.label + (i.detail ? "<span class='d'>" + i.detail + "</span>" : "") + "</td><td>" + (i.amount < 0 ? "-" : "") + ZT.fmtMoney(Math.abs(i.amount)) + "</td></tr>";
    }).join("");
    var total = b.final_fare != null ? b.final_fare : b.estimated_fare;
    $("fareBox").innerHTML = "<table class='fare-t'>" + h + "<tr class='total'><td>" + (b.final_fare != null ? "Final fare" : "Estimated total") + "</td><td>" + ZT.fmtMoney(total) + "</td></tr></table>" +
      (b.final_fare == null ? "<p class='muted small'>Final fare is confirmed at the end of the trip.</p>" : "");
  }

  function initStatic(t) {
    var b = t.booking;
    S.routePts = (b.route && b.route.length ? b.route : null) || [[b.pickup.lat, b.pickup.lng], [b.drop.lat, b.drop.lng]];
    ZT.pin(map, b.pickup.lat, b.pickup.lng, { type: "pickup", label: "Pickup" });
    ZT.pin(map, b.drop.lat, b.drop.lng, { type: "drop", label: "Drop" });
    S.base = L.polyline(S.routePts, { color: "#14171c", weight: 5, opacity: 0.22, interactive: false }).addTo(map);
    S.routeKm = 0; for (var i = 1; i < S.routePts.length; i++) S.routeKm += ZT.haversine(S.routePts[i - 1], S.routePts[i]);
    map.fitBounds(L.latLngBounds(S.routePts).pad(0.3));
    S.pins = true;
  }

  function showFinding(on, b) {
    $("finding").classList.toggle("hide", !on);
    if (on && !S.radar) { S.radar = ZT.radar(map, b.pickup.lat, b.pickup.lng); }
    if (!on && S.radar) { map.removeLayer(S.radar); S.radar = null; Object.keys(S.nearby).forEach(function (k) { S.nearby[k].remove(); delete S.nearby[k]; }); }
  }
  function loadNearby(b) {
    if (ROLE !== "customer") return;
    ZT.api("/api/v1/nearby-taxis/?lat=" + b.pickup.lat + "&lng=" + b.pickup.lng).then(function (r) {
      var seen = {};
      r.taxis.forEach(function (t) {
        seen[t.id] = 1;
        if (S.nearby[t.id]) S.nearby[t.id].moveTo(t.lat, t.lng, { duration: 3500, heading: t.heading });
        else S.nearby[t.id] = new ZT.Taxi(map, { lat: t.lat, lng: t.lng, heading: t.heading, size: 24, interactive: false, z: 300 });
      });
      Object.keys(S.nearby).forEach(function (k) { if (!seen[k]) { S.nearby[k].remove(); delete S.nearby[k]; } });
    }).catch(function () {});
  }

  function showDriver(b) {
    var d = b.driver; if (!d) { $("driverCard").classList.add("hide"); return; }
    $("driverCard").classList.remove("hide");
    $("drvName").textContent = d.name; $("drvModel").textContent = d.vehicle_model; $("drvPlate").textContent = d.vehicle || "";
    $("drvAvatar").innerHTML = d.photo ? "<img src='" + d.photo + "' alt=''>" : d.name.charAt(0).toUpperCase();
    $("drvCall").href = d.phone ? "tel:" + d.phone : "#";
  }

  function target(b) {
    return b.status === "started" ? [b.drop.lat, b.drop.lng] : [b.pickup.lat, b.pickup.lng];
  }

  function updateLeg(t) {
    var b = t.booking, p = t.driver_position;
    if (!p || ["assigned", "auto_assigned", "on_the_way", "started"].indexOf(b.status) < 0) {
      if (S.leg) { S.leg.remove(); S.leg = null; S.legKey = null; }
      return;
    }
    var pos = [p.lat, p.lng], tgt = target(b), key = b.status === "started" ? "drop" : "pickup";
    function draw() {
      var pts = ZT.trimRoute(S.legPts, pos);
      if (!S.leg) S.leg = ZT.animateRoute(map, pts, { revealMs: 1100 }); else S.leg.set(pts, false);
      // progress
      var rem = 0; for (var i = 1; i < pts.length; i++) rem += ZT.haversine(pts[i - 1], pts[i]);
      if (S.startDist == null || S.startKey !== key) { S.startDist = Math.max(rem, 0.05); S.startKey = key; }
      var pct = Math.max(0, Math.min(100, Math.round((1 - rem / S.startDist) * 100)));
      $("progWrap").classList.remove("hide");
      $("progLbl").textContent = key === "drop" ? "Trip progress" : "Driver to pickup";
      $("progBar").style.width = pct + "%"; $("progPct").textContent = pct + "%";
    }
    if (S.legKey !== key) {
      S.legKey = key; S.legPts = [pos, tgt];
      if (S.leg) { S.leg.remove(); S.leg = null; }
      var p0 = key === "drop" ? Promise.resolve({ points: S.routePts }) : ZT.fetchRoute(pos, tgt);
      p0.then(function (r) { S.legPts = r.points; draw(); });
    } else draw();
  }

  function apply(t) {
    var b = t.booking, p = t.driver_position, status = b.status, changed = status !== S.lastStatus;
    if (!S.pins) initStatic(t);
    $("hudStatus").textContent = b.status_label;
    var top = $("topStatus"); if (top) { top.textContent = b.status_label; top.className = "badge b-" + status; }
    setStepper(status); renderFare(b); showDriver(b);

    var finding = status === "requested" || status === "declined";
    showFinding(finding, b);
    if (finding && changed) { loadNearby(b); }

    if (p) {
      if (!S.taxi) {
        S.taxi = new ZT.Taxi(map, { lat: p.lat, lng: p.lng, heading: p.heading, size: 38, label: b.driver ? b.driver.name.split(" ")[0] : "", z: 900, status: "busy" });
        S.taxi.root.classList.add("me");
      } else S.taxi.moveTo(p.lat, p.lng, { duration: 3200, heading: p.heading });
      var live = !!p.at && (Date.now() - new Date(p.at).getTime()) < 120000;
      $("liveDot").classList.toggle("off", !live);
      $("hudSub").textContent = live ? "Live location" : "Waiting for GPS…";
      if (ROLE === "admin") { $("cityHud").classList.remove("hide"); $("cityTxt").innerHTML = "<span class='badge " + (p.inside_city ? "inside" : "outside") + "'>" + (p.inside_city ? "Inside the City" : "Outside the City") + "</span>"; }
    }
    updateLeg(t);

    if (t.eta_min != null && ["auto_assigned", "assigned", "on_the_way", "started"].indexOf(status) >= 0) {
      $("etaHud").classList.remove("hide"); $("etaMin").textContent = t.eta_min;
    } else $("etaHud").classList.add("hide");

    if (changed && p && !finding) {  // reframe the map when the phase changes
      var tg = target(b), pts = [[p.lat, p.lng], tg];
      map.flyToBounds(L.latLngBounds(pts).pad(0.5), { duration: 1.1, maxZoom: 16 });
    }
    if (changed && status === "arrived") { ZT.burst(map, b.pickup.lat, b.pickup.lng); ZT.beep && ZT.beep(); }
    var can = root.dataset.cancel === "1" && ["completed", "cancelled", "started"].indexOf(status) < 0;
    $("cancelBtn").classList.toggle("hide", !can);

    if (status === "completed" && !S.done) {
      S.done = true; ZT.burst(map, b.drop.lat, b.drop.lng); $("doneBox").classList.remove("hide"); ZT.countUp($("doneFare"), b.final_fare, { prefix: "₹" }); ZT.confetti();
      $("progWrap").classList.remove("hide"); $("progBar").style.width = "100%"; $("progPct").textContent = "100%";
      $("hudSub").textContent = "Arrived"; $("etaHud").classList.add("hide");
      if (S.leg) { S.leg.remove(); S.leg = null; }
      if (S.taxi) S.taxi.moveTo(b.drop.lat, b.drop.lng, { duration: 1800 });
      $("liveDot").classList.add("off");
    }
    if (status === "cancelled") { S.done = true; $("hudSub").textContent = "Cancelled"; showFinding(false, b); $("liveDot").classList.add("off"); }
    waitConsent(b); payInfo(b);
    S.lastStatus = status;
  }

  // Rapido-style waiting-charge consent: the driver asks, the customer must say OK before the trip starts
  function waitConsent(b) {
    var m = $("waitModal");
    if (ROLE !== "customer") return;
    if (b.wait_status === "requested" && b.status === "arrived") {
      if (!m) {
        m = document.createElement("div"); m.id = "waitModal"; m.className = "wm-back";
        m.innerHTML = "<div class='wm'><div class='wm-ico'>⏱️</div><h3>Driver is requesting waiting time</h3><p id='wmTxt'></p>" +
          "<div class='wm-rate'><b id='wmRate'></b><span id='wmFree'></span></div>" +
          "<button class='btn lg block' id='wmYes'>OK, I'll pay waiting charges</button><button class='btn ghost block' id='wmNo'>No, start the ride now</button></div>";
        document.body.appendChild(m);
        $("wmYes").onclick = function () { answer(true); }; $("wmNo").onclick = function () { answer(false); };
        if (ZT.beep) ZT.beep();
      }
      var w = b.wait_terms || {};
      $("wmTxt").textContent = "Your driver " + (b.driver ? b.driver.name.split(" ")[0] + " " : "") + "is waiting at the pickup point. Do you agree to wait? Charges are added to the final fare.";
      $("wmRate").textContent = "₹" + (w.rate_per_min != null ? w.rate_per_min : "-") + " / min  (₹" + (w.rate_per_hour || "-") + " / hr)";
      $("wmFree").textContent = w.free_minutes != null ? "First " + w.free_minutes + " min free" : "";
      requestAnimationFrame(function () { m.classList.add("on"); });
    } else if (m) { m.classList.remove("on"); setTimeout(function () { m.remove(); }, 300); }
  }
  function answer(ok) {
    var btns = document.querySelectorAll("#waitModal button"); btns.forEach(function (x) { x.disabled = true; });
    ZT.api("/api/v1/bookings/" + ID + "/waiting/", { method: "POST", body: { accept: ok } }).then(function () { return ZT.api("/api/v1/bookings/" + ID + "/track/"); }).then(function (t) { apply(t); })
      .catch(function (e) { btns.forEach(function (x) { x.disabled = false; }); ZT.toast && ZT.toast(e.message || "Try again", "error"); });
  }
  function payInfo(b) {
    var box = $("payInfo"); if (!box) return;
    if (b.status !== "completed") { box.classList.add("hide"); return; }
    box.classList.remove("hide");
    box.innerHTML = b.payment_method ? "<span class='badge info'>" + (b.payment_method === "upi" ? "Paid via UPI" : "Pay cash to driver") + "</span>" : "<span class='muted small'>Your driver will confirm payment (cash or UPI).</span>";
  }

  var failures = 0;
  function poll() {
    if (S.done) return;
    ZT.api("/api/v1/bookings/" + ID + "/track/").then(function (t) { failures = 0; apply(t); })
      .catch(function (e) { if (++failures > 2) $("hudSub").textContent = "Reconnecting…"; })
      .then(function () { setTimeout(poll, failures ? 6000 : (ZT.live && ZT.live.open ? 12000 : 3000)); });
  }
  // WebSocket frames (every second, pushed by the server) make the taxi move smoothly without polling
  document.addEventListener("zt:track", function (e) { if (!S.done && e.detail && String(e.detail.booking.id) === String(ID)) { failures = 0; apply(e.detail); } });
  $("cancelBtn").onclick = function () {
    if (!confirm("Cancel this booking?")) return;
    ZT.api("/api/v1/bookings/" + ID + "/cancel/", { method: "POST" }).then(function () { ZT.toast("Booking cancelled"); }).catch(function (e) { ZT.toast(e.message, "error"); });
  };
  poll();
})();
