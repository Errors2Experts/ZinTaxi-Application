/* Customer / Admin "new booking" screen: pickup & drop on a map, instant fare, ambient nearby taxis. */
(function () {
  "use strict";
  var city = ZT_CONFIG.city || { lat: 10.3673, lng: 77.9803, radius_km: 8 };
  var map = ZT.map("map", { zoom: 13 });
  ZT.cityLayer(map, city);
  var $ = function (id) { return document.getElementById(id); };
  // keep the route clear of the floating sheet (left panel on desktop, bottom sheet on phones)
  function pad() { return window.innerWidth >= 900 ? { paddingTopLeft: [450, 40], paddingBottomRight: [40, 40] } : { paddingTopLeft: [20, 60], paddingBottomRight: [20, Math.round(window.innerHeight * 0.5)] }; }
  var st = { pickup: null, drop: null, pins: {}, route: null, mode: "pickup", taxis: {}, est: 0 };

  /* ---------- placing points ---------- */
  function setPoint(kind, lat, lng, address, fly) {
    st[kind] = { lat: lat, lng: lng, address: address };
    if (st.pins[kind]) st.pins[kind].setLatLng([lat, lng]);
    else st.pins[kind] = ZT.pin(map, lat, lng, { type: kind === "pickup" ? "pickup" : "drop", label: kind === "pickup" ? "Pickup" : "Drop" });
    $(kind + "Input").value = address;
    if (fly) map.flyToBounds(L.latLng(lat, lng).toBounds(1400), Object.assign({ duration: 0.8 }, pad()));
    if (kind === "pickup") { loadNearby(); st.mode = "drop"; markMode(); }
    estimate();
  }
  function markMode() {
    $("modeP").classList.toggle("dark", st.mode === "pickup"); $("modeD").classList.toggle("dark", st.mode === "drop");
    $("modeP").classList.toggle("ghost", st.mode !== "pickup"); $("modeD").classList.toggle("ghost", st.mode !== "drop");
  }
  $("modeP").onclick = function () { st.mode = "pickup"; markMode(); ZT.toast("Tap the map to set pickup"); };
  $("modeD").onclick = function () { st.mode = "drop"; markMode(); ZT.toast("Tap the map to set drop"); };
  markMode();

  function reverse(lat, lng) {
    return fetch("https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=17&lat=" + lat + "&lon=" + lng, { headers: { Accept: "application/json" } })
      .then(function (r) { return r.json(); })
      .then(function (j) { return (j.display_name || "").split(",").slice(0, 3).join(",") || null; })
      .catch(function () { return null; });
  }
  map.on("click", function (e) {
    var kind = st.mode, lat = +e.latlng.lat.toFixed(6), lng = +e.latlng.lng.toFixed(6);
    setPoint(kind, lat, lng, "Pinned location (" + lat.toFixed(4) + ", " + lng.toFixed(4) + ")", false);
    reverse(lat, lng).then(function (name) { if (name && st[kind] && st[kind].lat === lat) { st[kind].address = name; $(kind + "Input").value = name; } });
  });

  $("locBtn").onclick = function () {
    if (!navigator.geolocation) return ZT.toast("Location is not available on this device", "error");
    navigator.geolocation.getCurrentPosition(function (p) {
      var lat = +p.coords.latitude.toFixed(6), lng = +p.coords.longitude.toFixed(6);
      setPoint("pickup", lat, lng, "My current location", true);
      reverse(lat, lng).then(function (n) { if (n) { st.pickup.address = n; $("pickupInput").value = n; } });
    }, function () { ZT.toast("Could not read your location - please allow GPS or tap the map", "error"); }, { enableHighAccuracy: true, timeout: 8000 });
  };

  /* ---------- address search (OpenStreetMap Nominatim; swap for Google Places if preferred) ---------- */
  function wireSearch(kind) {
    var input = $(kind + "Input"), box = $(kind + "Sugg"), timer = null;
    input.addEventListener("input", function () {
      clearTimeout(timer);
      var q = input.value.trim();
      if (q.length < 3) { box.classList.add("hide"); return; }
      timer = setTimeout(function () {
        var d = 0.5, vb = [city.lng - d, city.lat + d, city.lng + d, city.lat - d].join(",");
        fetch("https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&countrycodes=in&viewbox=" + vb + "&q=" + encodeURIComponent(q))
          .then(function (r) { return r.json(); })
          .then(function (rows) {
            box.innerHTML = "";
            if (!rows.length) { box.innerHTML = "<div class='muted'>No results - try tapping the map</div>"; box.classList.remove("hide"); return; }
            rows.forEach(function (r) {
              var div = document.createElement("div");
              div.textContent = r.display_name.split(",").slice(0, 4).join(",");
              div.onclick = function () { box.classList.add("hide"); setPoint(kind, +r.lat, +r.lon, div.textContent, true); };
              box.appendChild(div);
            });
            box.classList.remove("hide");
          }).catch(function () { box.classList.add("hide"); });
      }, 450);
    });
    document.addEventListener("click", function (e) { if (!box.contains(e.target) && e.target !== input) box.classList.add("hide"); });
  }
  wireSearch("pickup"); wireSearch("drop");

  /* ---------- nearby taxis (ambient animation) ---------- */
  function loadNearby() {
    if (!st.pickup) return;
    ZT.api("/api/v1/nearby-taxis/?lat=" + st.pickup.lat + "&lng=" + st.pickup.lng).then(function (r) {
      var seen = {};
      r.taxis.forEach(function (t) {
        seen[t.id] = true;
        if (st.taxis[t.id]) st.taxis[t.id].moveTo(t.lat, t.lng, { duration: 4500, heading: t.heading });
        else st.taxis[t.id] = new ZT.Taxi(map, { lat: t.lat, lng: t.lng, heading: t.heading, size: 26, status: "available", interactive: false, z: 400 });
      });
      Object.keys(st.taxis).forEach(function (id) { if (!seen[id]) { st.taxis[id].remove(); delete st.taxis[id]; } });
      var n = r.taxis.length, near = r.taxis.length ? Math.min.apply(null, r.taxis.map(function (t) { return t.km; })) : null;
      $("nearTxt").textContent = n ? n + " taxi" + (n > 1 ? "s" : "") + " near you" : "No taxis nearby right now";
      document.querySelectorAll("[data-eta]").forEach(function (el) { el.textContent = n ? "Taxi in ~" + Math.max(1, Math.round(near * 1.3 / 30 * 60)) + " min" : "Finding a taxi for you"; });
      $("nearSub").textContent = n ? "Nearest ~" + Math.max(1, Math.round(near * 1.3 / 30 * 60)) + " min away" : "We'll still try to find one";
    }).catch(function () {});
  }
  setInterval(loadNearby, 5000);

  /* ---------- fare estimate ---------- */
  function tripType() { return document.querySelector("input[name=tt]:checked").value; }
  function row(label, detail, amount, i) {
    var neg = amount < 0;
    return '<tr class="row-in ' + (neg ? "neg" : "") + '" style="animation-delay:' + i * 70 + 'ms"><td>' + label + (detail ? '<span class="d">' + detail + "</span>" : "") + "</td><td>" + (neg ? "-" : "") + ZT.fmtMoney(Math.abs(amount)) + "</td></tr>";
  }
  var cache = {}, TYPES = Array.prototype.map.call(document.querySelectorAll("input[name=tt]"), function (r) { return r.value; });
  function showDetails(r) {
    var f = r.fare, h = "";
    f.items.forEach(function (i, k) { h += row(i.label, i.detail, i.amount, k); });
    h += '<tr class="total"><td>Total</td><td>' + ZT.fmtMoney(f.total) + "</td></tr>";
    $("fareRows").innerHTML = '<table class="fare-t">' + h + "</table>";
    var inPct = Math.round(f.inside_fraction * 100);
    $("cityNote").textContent = inPct + "% of this trip is inside city limits (" + (city.name || "city") + ") - priced at the inside-city rate; the rest at the outside rate.";
    $("bookBtn").textContent = "🚖 Book · " + ZT.fmtMoney(f.total);
  }
  function estimate() {
    $("bookBtn").disabled = true; $("bookBtn").textContent = "🚖 Book now";
    if (!st.pickup || !st.drop) { $("rides").classList.add("hide"); $("bookHint").textContent = !st.pickup ? "Set your pickup point first." : "Now choose where you want to go."; return; }
    var my = ++st.est, key = JSON.stringify([st.pickup.lat, st.pickup.lng, st.drop.lat, st.drop.lng]);
    $("rides").classList.remove("hide");
    document.querySelectorAll("[data-price]").forEach(function (el) { el.textContent = "···"; el.classList.add("load"); });
    $("bookHint").textContent = "Finding the best fares…";
    Promise.all(TYPES.map(function (t) {
      return ZT.api("/api/v1/fare/estimate/", { method: "POST", body: { trip_type: t, pickup: st.pickup, drop: st.drop } }).then(function (r) { return [t, r]; });
    })).then(function (all) {
      if (my !== st.est) return;
      cache = {}; all.forEach(function (x) { cache[x[0]] = x[1]; });
      var first = all[0][1], pts = first.route.geometry;
      if (st.route) st.route.remove(); if (st.comet) st.comet.remove();
      st.route = ZT.animateRoute(map, pts, {});
      st.comet = ZT.comet(map, pts, {});
      map.flyToBounds(L.latLngBounds(pts).pad(0.15), Object.assign({ duration: 1 }, pad()));
      all.forEach(function (x) {
        var el = document.querySelector('[data-price="' + x[0] + '"]'); el.classList.remove("load");
        ZT.countUp(el, x[1].fare.total, { prefix: "₹", duration: 900 });
      });
      $("distBadge").textContent = first.route.distance_km + " km · " + Math.round(first.route.duration_min) + " min";
      showDetails(cache[tripType()]);
      $("bookBtn").disabled = false;
      $("bookHint").textContent = "No hidden charges - GST & fees are itemised under Fare details.";
    }).catch(function (e) { $("bookHint").textContent = e.message; });
  }
  $("fareToggle").onclick = function () { var c = $("fareCard"); c.classList.toggle("hide"); this.textContent = c.classList.contains("hide") ? "Fare details ▾" : "Fare details ▴"; };
  document.querySelectorAll(".rd-mini").forEach(function (el) { el.innerHTML = ZT.carSvg("#FFC400"); });
  document.querySelectorAll("input[name=tt]").forEach(function (r) { r.addEventListener("change", function () { if (cache[tripType()]) { showDetails(cache[tripType()]); $("bookBtn").classList.remove("pop"); void $("bookBtn").offsetWidth; $("bookBtn").classList.add("pop"); } }); });

  /* ---------- submit ---------- */
  $("bookBtn").onclick = function () {
    var btn = this; btn.disabled = true; btn.textContent = "Booking…";
    var body = { pickup: st.pickup, drop: st.drop, trip_type: tripType(), passengers: +$("pax").value || 1, notes: $("notes").value };
    if ($("when").value) body.pickup_time = $("when").value;
    if (window.ZT_PAGE && ZT_PAGE.admin) body.customer_id = $("customerId").value;
    ZT.api("/api/v1/bookings/", { method: "POST", body: body }).then(function (b) {
      location.href = (ZT_PAGE.admin ? "/manage/bookings/" : "/customer/bookings/") + b.id + "/";
    }).catch(function (e) { ZT.toast(e.message, "error"); btn.disabled = false; btn.textContent = "🚖 Book now"; });
  };

  // initial: fit the whole city
  map.fitBounds(L.latLng(city.lat, city.lng).toBounds(city.radius_km * 1500), pad());
})();
