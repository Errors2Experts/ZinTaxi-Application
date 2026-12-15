/* Zip Taxi animation + map toolkit (Leaflet).
 *
 *  ZT.map(id, opts)                 map with offline-friendly grid background
 *  new ZT.Taxi(map, opts)           car marker: glides between GPS fixes, rotates to its heading, pulse ring
 *  ZT.runPath(taxi, pts, opts)      drive a car along a polyline at a given speed (demo / simulator)
 *  ZT.animateRoute(map, pts, opts)  route that "draws itself" then keeps a flowing dash animation
 *  ZT.pin(map, lat, lng, opts)      pickup / drop pin with drop-in bounce + ripple
 *  ZT.radar(map, lat, lng)          radar rings ("finding your driver")
 *  ZT.cityLayer(map, city)          animated city boundary
 *  ZT.fetchRoute(a, b)              road route from OSRM (falls back to a straight line)
 *  ZT.api(url, opts)                fetch + CSRF helper for the REST API
 */
(function (global) {
  "use strict";
  var ZT = (global.ZT = global.ZT || {});
  var CFG = (global.ZT_CONFIG = global.ZT_CONFIG || {});
  var cfgEl = document.getElementById("zt-config");
  if (cfgEl) { try { Object.assign(CFG, JSON.parse(cfgEl.textContent)); } catch (e) { /* ignore */ } }

  /* ---------------------------------------------------------------- math */
  var R = 6371.0088;
  function rad(d) { return (d * Math.PI) / 180; }
  function deg(r) { return (r * 180) / Math.PI; }
  ZT.haversine = function (a, b) {
    var dLat = rad(b[0] - a[0]), dLng = rad(b[1] - a[1]);
    var s = Math.sin(dLat / 2) * Math.sin(dLat / 2) + Math.cos(rad(a[0])) * Math.cos(rad(b[0])) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * R * Math.asin(Math.sqrt(s));
  };
  ZT.bearing = function (a, b) {
    var p1 = rad(a[0]), p2 = rad(b[0]), dl = rad(b[1] - a[1]);
    var y = Math.sin(dl) * Math.cos(p2);
    var x = Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl);
    return (deg(Math.atan2(y, x)) + 360) % 360;
  };
  function lerp(a, b, t) { return a + (b - a) * t; }
  function shortestDelta(from, to) { return ((to - from + 540) % 360) - 180; }
  ZT.lerp = lerp;

  /* ----------------------------------------------------------------- api */
  function cookie(name) {
    var m = document.cookie.match("(^|;)\\s*" + name + "=([^;]+)");
    return m ? decodeURIComponent(m[2]) : "";
  }
  ZT.api = function (url, opts) {
    opts = opts || {};
    var headers = { Accept: "application/json" };
    var init = { method: opts.method || "GET", headers: headers, credentials: "same-origin" };
    if (opts.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(opts.body);
    }
    if (init.method !== "GET") headers["X-CSRFToken"] = cookie("csrftoken");
    return fetch(url, init).then(function (r) {
      return r.text().then(function (t) {
        var data = {};
        try { data = t ? JSON.parse(t) : {}; } catch (e) { /* non-JSON */ }
        if (!r.ok) { var err = new Error(data.detail || "Request failed (" + r.status + ")"); err.status = r.status; err.data = data; throw err; }
        return data;
      });
    });
  };

  /* ----------------------------------------------------------------- map */
  ZT.map = function (id, opts) {
    opts = opts || {};
    var city = CFG.city || { lat: 10.3673, lng: 77.9803 };
    var map = L.map(id, { zoomControl: false, attributionControl: true, zoomSnap: 0.25, center: opts.center || [city.lat, city.lng], zoom: opts.zoom || 13, preferCanvas: false });
    L.control.zoom({ position: "bottomright" }).addTo(map);
    if (CFG.tileUrl) {
      L.tileLayer(CFG.tileUrl, { maxZoom: 19, attribution: CFG.attribution || "" }).addTo(map);
    }
    map.getContainer().classList.add("zt-map");
    return map;
  };

  /* ---------------------------------------------------------------- icons */
  var COLORS = { available: "#FFC400", busy: "#FF7A1A", offline: "#9AA3AF", me: "#FFC400", ghost: "#FFD84D" };
  function carSvg(color) {
    var dark = "#1b1d22";
    return (
      '<svg class="zt-car-svg" viewBox="0 0 40 72" xmlns="http://www.w3.org/2000/svg">' +
      '<rect x="3" y="6" width="34" height="62" rx="14" fill="rgba(0,0,0,.28)" transform="translate(1.5 3)"/>' +
      '<rect x="3" y="3" width="34" height="64" rx="14" fill="' + color + '" stroke="' + dark + '" stroke-width="1.6"/>' +
      '<path d="M8 23 Q20 16.5 32 23 L30.2 33 Q20 29.8 9.8 33 Z" fill="#26364a" stroke="' + dark + '" stroke-width=".8"/>' +
      '<rect x="9" y="33" width="22" height="17" rx="4" fill="' + dark + '" opacity=".16"/>' +
      '<path d="M10 51.5 Q20 54.5 30 51.5 L32 58 Q20 62 8 58 Z" fill="#26364a" stroke="' + dark + '" stroke-width=".8"/>' +
      '<rect x="6.5" y="4.5" width="7.5" height="4.2" rx="2" fill="#fff6bf"/><rect x="26" y="4.5" width="7.5" height="4.2" rx="2" fill="#fff6bf"/>' +
      '<rect x="6.5" y="63" width="7.5" height="3" rx="1.5" fill="#ff4d4d"/><rect x="26" y="63" width="7.5" height="3" rx="1.5" fill="#ff4d4d"/>' +
      '<rect x="14" y="37.5" width="12" height="7" rx="2" fill="' + dark + '"/>' +
      '<text x="20" y="43" font-size="4.6" font-weight="800" text-anchor="middle" fill="#FFC400" font-family="Arial,sans-serif">TAXI</text>' +
      '<rect x="0.5" y="25" width="3.2" height="5" rx="1.5" fill="' + dark + '"/><rect x="36.3" y="25" width="3.2" height="5" rx="1.5" fill="' + dark + '"/>' +
      "</svg>"
    );
  }
  ZT.carSvg = carSvg;

  /* ---------------------------------------------------------------- Taxi */
  function Taxi(map, o) {
    o = o || {};
    this.map = map;
    this.status = o.status || "available";
    this.size = o.size || 34;
    this.heading = o.heading || 0;
    this._raf = null;
    this.trail = o.trail !== undefined ? o.trail : o.interactive !== false;
    this._lastTrail = 0;
    this.pos = [o.lat, o.lng];
    var html =
      '<div class="zt-taxi zt-st-' + this.status + (o.pulse === false ? "" : " zt-has-pulse") + '">' +
      '<span class="zt-pulse"></span><span class="zt-pulse zt-pulse2"></span>' +
      '<div class="zt-car" style="width:' + this.size + "px;height:" + this.size * 1.8 + "px;margin-left:-" + this.size / 2 + "px;margin-top:-" + this.size * 0.9 + 'px">' + carSvg(o.color || COLORS[this.status] || COLORS.available) + '<span class="zt-beam"></span></div>' +
      (o.label ? '<span class="zt-taxi-label">' + o.label + "</span>" : "") +
      "</div>";
    this.marker = L.marker(this.pos, {
      icon: L.divIcon({ className: "zt-taxi-icon", html: html, iconSize: [this.size, this.size], iconAnchor: [this.size / 2, this.size / 2] }),
      zIndexOffset: o.z || 500, interactive: o.interactive !== false, keyboard: false,
    }).addTo(map);
    this.el = this.marker.getElement();
    this.carEl = this.el.querySelector(".zt-car");
    this.root = this.el.querySelector(".zt-taxi");
    this._applyHeading(this.heading);
    var self = this;
    requestAnimationFrame(function () { self.root.classList.add("zt-in"); }); // pop-in animation
  }
  Taxi.prototype._applyHeading = function (h) {
    this.carEl.style.transform = "rotate(" + h + "deg)";
  };
  Taxi.prototype.setStatus = function (st) {
    if (st === this.status) return;
    this.root.classList.remove("zt-st-" + this.status);
    this.root.classList.add("zt-st-" + st);
    this.status = st;
    this.carEl.innerHTML = carSvg(COLORS[st] || COLORS.available);
  };
  Taxi.prototype.setLabel = function (txt) {
    var l = this.root.querySelector(".zt-taxi-label");
    if (l) l.textContent = txt;
  };
  Taxi.prototype.latlng = function () { return this.pos.slice(); };
  /* Called every animation frame while the car is moving: headlight beam on, fading motion trail behind it. */
  Taxi.prototype._motion = function () {
    var self = this;
    if (!this._moving) { this._moving = true; this.root.classList.add("zt-moving"); }
    clearTimeout(this._mt);
    this._mt = setTimeout(function () { self._moving = false; self.root.classList.remove("zt-moving"); }, 900);
    var now = Date.now();
    if (this.trail && now - this._lastTrail > 110) {
      this._lastTrail = now;
      var dot = L.circleMarker(this.pos, { radius: 5, stroke: false, fillColor: "#FFC400", fillOpacity: 0.75, interactive: false, className: "zt-trail-dot" }).addTo(this.map);
      var map = this.map;
      setTimeout(function () { map.removeLayer(dot); }, 1500);
    }
  };
  Taxi.prototype.stop = function () { if (this._raf) cancelAnimationFrame(this._raf); this._raf = null; };
  Taxi.prototype.jump = function (lat, lng, heading) {
    this.stop();
    this.pos = [lat, lng];
    this.marker.setLatLng(this.pos);
    if (heading != null) { this.heading = heading; this._applyHeading(heading); }
  };
  /* Glide to a new GPS fix. Linear easing so consecutive fixes flow together without stop-go. */
  Taxi.prototype.moveTo = function (lat, lng, o) {
    o = o || {};
    var self = this, from = this.pos.slice(), to = [lat, lng];
    var dist = ZT.haversine(from, to);
    if (dist < 0.0005) { if (o.heading != null) this._turn(o.heading); return; }
    var duration = o.duration || 3000;
    var target = o.heading != null ? o.heading : ZT.bearing(from, to);
    var h0 = this.heading, dh = shortestDelta(h0 % 360, target);
    if (dist > 2) { this.jump(lat, lng, target); return; } // teleport on very large jumps
    this.stop();
    var t0 = null;
    function step(ts) {
      if (t0 === null) t0 = ts;
      var t = Math.min(1, (ts - t0) / duration);
      self.pos = [lerp(from[0], to[0], t), lerp(from[1], to[1], t)];
      self.marker.setLatLng(self.pos); self._motion();
      var ht = Math.min(1, t / 0.35); // turn in the first third of the move
      self.heading = h0 + dh * (1 - Math.pow(1 - ht, 3));
      self._applyHeading(self.heading);
      if (t < 1) self._raf = requestAnimationFrame(step); else { self._raf = null; if (o.done) o.done(); }
    }
    this._raf = requestAnimationFrame(step);
  };
  Taxi.prototype._turn = function (target) {
    this.heading = this.heading + shortestDelta(this.heading % 360, target);
    this._applyHeading(this.heading);
  };
  Taxi.prototype.remove = function () { this.stop(); this.root.classList.add("zt-out"); var m = this.marker, map = this.map; setTimeout(function () { map.removeLayer(m); }, 350); };
  Taxi.prototype.on = function (ev, fn) { this.marker.on(ev, fn); return this; };
  ZT.Taxi = Taxi;

  /* ------------------------------------------------------------- runPath */
  /* Drive a Taxi along pts [[lat,lng],...] at speedKmh * speedup. Returns a controller. */
  ZT.runPath = function (taxi, pts, o) {
    o = o || {};
    pts = pts.filter(function (p, i) { return i === 0 || ZT.haversine(pts[i - 1], p) > 0.0001; });
    var cum = [0];
    for (var i = 1; i < pts.length; i++) cum.push(cum[i - 1] + ZT.haversine(pts[i - 1], pts[i]));
    var total = cum[cum.length - 1];
    var ctl = { speed: (o.speedKmh || 40) * (o.speedup || 1), paused: false, done: false, travelled: 0, total: total };
    if (pts.length < 2 || total === 0) { ctl.done = true; if (o.onDone) setTimeout(o.onDone, 0); return ctl; }
    taxi.jump(pts[0][0], pts[0][1], ZT.bearing(pts[0], pts[1]));
    var seg = 0, last = null, hdg = taxi.heading;
    function frame(ts) {
      if (ctl.done) return;
      if (last === null) last = ts;
      var dt = (ts - last) / 1000; last = ts;
      if (!ctl.paused) {
        ctl.travelled = Math.min(total, ctl.travelled + (ctl.speed / 3600) * dt);
        while (seg < pts.length - 2 && cum[seg + 1] < ctl.travelled) seg++;
        var segLen = cum[seg + 1] - cum[seg] || 1e-9;
        var f = Math.min(1, (ctl.travelled - cum[seg]) / segLen);
        var a = pts[seg], b = pts[seg + 1];
        var p = [lerp(a[0], b[0], f), lerp(a[1], b[1], f)];
        // look ahead ~25 m for a smooth steering angle
        var ahead = Math.min(total, ctl.travelled + 0.025), s2 = seg;
        while (s2 < pts.length - 2 && cum[s2 + 1] < ahead) s2++;
        var f2 = Math.min(1, (ahead - cum[s2]) / ((cum[s2 + 1] - cum[s2]) || 1e-9));
        var q = [lerp(pts[s2][0], pts[s2 + 1][0], f2), lerp(pts[s2][1], pts[s2 + 1][1], f2)];
        if (ZT.haversine(p, q) > 0.002) {
          var target = ZT.bearing(p, q);
          hdg = hdg + shortestDelta(hdg % 360, target) * 0.12;
        }
        taxi.pos = p; taxi.marker.setLatLng(p); taxi.heading = hdg; taxi._applyHeading(hdg); taxi._motion();
        if (o.onProgress) o.onProgress(ctl.travelled / total, p, hdg, seg);
        if (ctl.travelled >= total) { ctl.done = true; if (o.onDone) o.onDone(); return; }
      }
      ctl.raf = requestAnimationFrame(frame);
    }
    ctl.raf = requestAnimationFrame(frame);
    ctl.stop = function () { ctl.done = true; cancelAnimationFrame(ctl.raf); };
    ctl.pause = function () { ctl.paused = true; };
    ctl.resume = function () { ctl.paused = false; };
    return ctl;
  };

  /* --------------------------------------------------------------- routes */
  ZT.trimRoute = function (pts, pos) {
    if (!pts || !pts.length) return [pos];
    var best = 0, bd = Infinity;
    for (var i = 0; i < pts.length; i++) { var d = ZT.haversine(pts[i], pos); if (d < bd) { bd = d; best = i; } }
    return [pos].concat(pts.slice(best + 1));
  };
  /* Route that draws itself (~1.2 s) and then keeps a flowing dash. Returns {set(pts), remove(), line}. */
  ZT.animateRoute = function (map, pts, o) {
    o = o || {};
    var casing = L.polyline([], { color: "#111", weight: (o.weight || 6) + 4, opacity: 0.22, lineCap: "round", interactive: false, className: "zt-route-casing" }).addTo(map);
    var line = L.polyline([], { color: o.color || "#FFC400", weight: o.weight || 6, opacity: 1, lineCap: "round", lineJoin: "round", interactive: false, className: "zt-route-flow" + (o.dashed ? " zt-dashed" : "") }).addTo(map);
    var raf = null;
    function reveal(points, ms) {
      if (raf) cancelAnimationFrame(raf);
      var n = points.length, t0 = null;
      if (n < 3 || ms === 0) { casing.setLatLngs(points); line.setLatLngs(points); return; }
      function step(ts) {
        if (t0 === null) t0 = ts;
        var t = Math.min(1, (ts - t0) / ms), k = Math.max(2, Math.ceil(n * (1 - Math.pow(1 - t, 2))));
        var sl = points.slice(0, k);
        casing.setLatLngs(sl); line.setLatLngs(sl);
        if (t < 1) raf = requestAnimationFrame(step); else raf = null;
      }
      raf = requestAnimationFrame(step);
    }
    reveal(pts || [], o.reveal === false ? 0 : o.revealMs || 1200);
    return {
      line: line,
      set: function (p, animate) { if (animate) reveal(p, 700); else { if (raf) cancelAnimationFrame(raf); casing.setLatLngs(p); line.setLatLngs(p); } },
      remove: function () { if (raf) cancelAnimationFrame(raf); map.removeLayer(line); map.removeLayer(casing); },
      bounds: function () { return line.getBounds(); },
    };
  };

  /* Glowing comet that races along a route again and again (route preview). */
  ZT.comet = function (map, pts, o) {
    o = o || {};
    var cum = [0], i;
    for (i = 1; i < pts.length; i++) cum.push(cum[i - 1] + ZT.haversine(pts[i - 1], pts[i]));
    var total = cum[cum.length - 1] || 1e-9, ms = o.ms || 2600, dead = false, raf = null, t0 = null;
    var m = L.marker(pts[0], { icon: L.divIcon({ className: "zt-pin-icon", html: '<div class="zt-comet"><i></i></div>', iconSize: [0, 0] }), interactive: false, zIndexOffset: 800 }).addTo(map);
    function at(d) { var k = 0; while (k < pts.length - 2 && cum[k + 1] < d) k++; var f = Math.min(1, (d - cum[k]) / ((cum[k + 1] - cum[k]) || 1e-9)); return [lerp(pts[k][0], pts[k + 1][0], f), lerp(pts[k][1], pts[k + 1][1], f)]; }
    function step(ts) {
      if (dead) return; if (t0 === null) t0 = ts;
      var t = ((ts - t0) % (ms + 700)) / ms; if (t > 1) t = 1;
      var e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      m.setLatLng(at(e * total));
      var el = m.getElement(); if (el) el.style.opacity = t >= 1 ? 0 : 1;
      raf = requestAnimationFrame(step);
    }
    raf = requestAnimationFrame(step);
    return { remove: function () { dead = true; if (raf) cancelAnimationFrame(raf); map.removeLayer(m); } };
  };
  /* Celebration burst (expanding rings + sparks) at a map point - used on arrival / completion. */
  ZT.burst = function (map, lat, lng) {
    var sparks = "";
    for (var k = 0; k < 14; k++) sparks += '<s style="--a:' + k * (360 / 14) + 'deg;--d:' + (34 + Math.random() * 26) + 'px"></s>';
    var m = L.marker([lat, lng], { icon: L.divIcon({ className: "zt-pin-icon", html: '<div class="zt-burst"><b></b><b class="b2"></b>' + sparks + "</div>", iconSize: [0, 0] }), interactive: false, zIndexOffset: 900 }).addTo(map);
    setTimeout(function () { map.removeLayer(m); }, 1800);
  };

  var routeCache = {};
  ZT.fetchRoute = function (a, b) {
    var key = [a[0].toFixed(4), a[1].toFixed(4), b[0].toFixed(4), b[1].toFixed(4)].join(",");
    if (routeCache[key]) return Promise.resolve(routeCache[key]);
    var fallback = { points: [a, b], km: ZT.haversine(a, b) * 1.3, road: false };
    if (!CFG.osrm) return Promise.resolve(fallback);
    var url = CFG.osrm + "/route/v1/driving/" + a[1] + "," + a[0] + ";" + b[1] + "," + b[0] + "?overview=full&geometries=geojson";
    var ctl = typeof AbortController !== "undefined" ? new AbortController() : null;
    var timer = setTimeout(function () { if (ctl) ctl.abort(); }, 3500);
    return fetch(url, ctl ? { signal: ctl.signal } : {})
      .then(function (r) { return r.json(); })
      .then(function (j) {
        clearTimeout(timer);
        var r0 = j.routes[0];
        var res = { points: r0.geometry.coordinates.map(function (c) { return [c[1], c[0]]; }), km: r0.distance / 1000, road: true };
        routeCache[key] = res;
        return res;
      })
      .catch(function () { clearTimeout(timer); return fallback; });
  };

  /* ---------------------------------------------------------------- pins */
  ZT.pin = function (map, lat, lng, o) {
    o = o || {};
    var kind = o.type || "pickup";
    var html = '<div class="zt-pin zt-pin-' + kind + '"><span class="zt-ripple"></span><span class="zt-ripple zt-ripple2"></span>' +
      '<div class="zt-pin-head"><i></i></div>' + (o.label ? '<span class="zt-pin-label">' + o.label + "</span>" : "") + "</div>";
    var m = L.marker([lat, lng], { icon: L.divIcon({ className: "zt-pin-icon", html: html, iconSize: [30, 40], iconAnchor: [15, 38] }), zIndexOffset: 300, interactive: false }).addTo(map);
    return m;
  };
  ZT.radar = function (map, lat, lng) {
    var html = '<div class="zt-radar"><span></span><span></span><span></span><i class="zt-sweep"></i></div>';
    return L.marker([lat, lng], { icon: L.divIcon({ className: "zt-radar-icon", html: html, iconSize: [10, 10], iconAnchor: [5, 5] }), interactive: false, zIndexOffset: 100 }).addTo(map);
  };
  ZT.cityLayer = function (map, city) {
    if (!city) return null;
    var style = { color: "#d99a00", weight: 2, dashArray: "8 8", fillColor: "#FFC400", fillOpacity: 0.06, className: "zt-city", interactive: false };
    var layer = city.polygon ? L.polygon(city.polygon, style) : L.circle([city.lat, city.lng], Object.assign({ radius: city.radius_km * 1000 }, style));
    return layer.addTo(map);
  };

  /* ------------------------------------------------------------- helpers */
  ZT.countUp = function (el, to, o) {
    o = o || {};
    var from = parseFloat(el.dataset.v || "0"), t0 = null, dur = o.duration || 900;
    el.dataset.v = to;
    function step(ts) {
      if (t0 === null) t0 = ts;
      var t = Math.min(1, (ts - t0) / dur), e = 1 - Math.pow(1 - t, 3), v = from + (to - from) * e;
      el.textContent = (o.prefix || "") + (o.decimals ? v.toFixed(o.decimals) : Math.round(v).toLocaleString("en-IN"));
      if (t < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  };
  ZT.fmtMoney = function (n) { return "₹" + Number(n).toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 2 }); };
  ZT.toast = function (msg, kind) {
    var host = document.getElementById("toasts");
    if (!host) { host = document.createElement("div"); host.id = "toasts"; document.body.appendChild(host); }
    var t = document.createElement("div");
    t.className = "toast " + (kind || "");
    t.textContent = msg;
    host.appendChild(t);
    setTimeout(function () { t.classList.add("out"); setTimeout(function () { t.remove(); }, 400); }, 4200);
  };
  ZT.beep = function () {
    try {
      var ctx = new (global.AudioContext || global.webkitAudioContext)(), o = ctx.createOscillator(), g = ctx.createGain();
      o.type = "sine"; o.frequency.value = 880; g.gain.value = 0.06; o.connect(g); g.connect(ctx.destination);
      o.start(); o.frequency.setValueAtTime(1175, ctx.currentTime + 0.12); o.stop(ctx.currentTime + 0.28);
    } catch (e) { /* audio blocked */ }
  };
  ZT.confetti = function (host) {
    host = host || document.body;
    var box = document.createElement("div"); box.className = "confetti"; host.appendChild(box);
    var colors = ["#FFC400", "#1b1d22", "#2ecc71", "#ff7a1a", "#4aa3ff"];
    for (var i = 0; i < 46; i++) {
      var s = document.createElement("i");
      s.style.left = Math.random() * 100 + "%"; s.style.background = colors[i % colors.length];
      s.style.animationDelay = Math.random() * 0.5 + "s"; s.style.animationDuration = 1.6 + Math.random() * 1.4 + "s";
      s.style.transform = "rotate(" + Math.random() * 360 + "deg)";
      box.appendChild(s);
    }
    setTimeout(function () { box.remove(); }, 3600);
  };
})(window);
