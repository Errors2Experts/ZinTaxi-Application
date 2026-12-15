/* Shared UI: real-time WebSocket (instant notifications + live trip frames), bell, native notifications.
 * Opens ONE socket per page: /ws/live/?since=<last seen notification id>[&booking=<id>].
 * - New notifications are pushed the moment they are created: toast + chime + bell + OS notification. No refresh needed.
 * - The last seen id is kept per user in localStorage, so reloading the page never repeats old notifications.
 * - If the socket cannot connect (old proxy, offline) the page falls back to slow polling automatically. */
(function () {
  "use strict";
  window.ZT = window.ZT || {};
  var cfg = {};
  try { cfg = JSON.parse((document.getElementById("zt-config") || {}).textContent || "{}"); } catch (e) {}
  var me = cfg.user;
  // minimal helpers for pages that do not load the map toolkit (taxi.js replaces these with the full versions)
  ZT.toast = ZT.toast || function (msg) {
    var host = document.getElementById("toasts");
    if (!host) { host = document.createElement("div"); host.id = "toasts"; document.body.appendChild(host); }
    var t = document.createElement("div"); t.className = "toast"; t.textContent = msg; host.appendChild(t);
    setTimeout(function () { t.classList.add("out"); setTimeout(function () { t.remove(); }, 400); }, 4200);
  };
  ZT.api = ZT.api || function (u) { return fetch(u, { credentials: "same-origin", headers: { Accept: "application/json" } }).then(function (r) { return r.json(); }); };
  var bell = document.getElementById("bell");
  var dot = document.getElementById("bellDot");
  ZT.live = { open: false };
  if (!me) return;

  var KEY = "zt_last_notif_" + me.id;
  var lastSeen = parseInt(localStorage.getItem(KEY) || "-1", 10);
  var shown = {};
  var trackEl = document.getElementById("trackRoot");

  function setCount(n) {
    if (!dot) return;
    dot.textContent = n > 99 ? "99+" : n;
    dot.classList.toggle("hide", !(n > 0));
  }
  function remember(id) { if (id > lastSeen) { lastSeen = id; try { localStorage.setItem(KEY, String(id)); } catch (e) {} } }

  function announce(n) {
    if (shown[n.id]) return; shown[n.id] = 1;
    remember(n.id);
    if (ZT.toast) ZT.toast(n.title + " - " + n.message);
    if (bell) { bell.classList.remove("ring"); void bell.offsetWidth; bell.classList.add("ring"); }
    if (window.ZT.beep && (n.kind === "assignment" || n.kind === "status")) { try { ZT.beep(); } catch (e) {} }
    if ("Notification" in window && Notification.permission === "granted" && document.visibilityState !== "visible") {
      try { new Notification(n.title, { body: n.message, icon: "/static/img/icon-192.png", tag: "zt-" + n.id }); } catch (e) {}
    }
    document.dispatchEvent(new CustomEvent("zt:notification", { detail: n }));
  }

  // ------------------------------------------------------------- WebSocket
  var ws = null, retry = 0, pollTimer = null;
  function url() {
    var q = "?since=" + lastSeen + (trackEl ? "&booking=" + trackEl.dataset.id : "");
    return (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws/live/" + q;
  }
  function connect() {
    if (!("WebSocket" in window)) return startPolling();
    try { ws = new WebSocket(url()); } catch (e) { return startPolling(); }
    ws.onopen = function () { retry = 0; ZT.live.open = true; stopPolling(); document.documentElement.classList.add("zt-live"); };
    ws.onmessage = function (ev) {
      var m; try { m = JSON.parse(ev.data); } catch (e) { return; }
      if (m.type === "hello") { setCount(m.unread); if (lastSeen < 0) remember(m.last_id); }
      else if (m.type === "notification") { if (m.unread != null) setCount(m.unread); announce(m); }
      else if (m.type === "track") { document.dispatchEvent(new CustomEvent("zt:track", { detail: m.data })); }
    };
    ws.onclose = function () {
      ZT.live.open = false; document.documentElement.classList.remove("zt-live");
      startPolling();
      setTimeout(connect, Math.min(15000, 1000 * Math.pow(2, retry++)));
    };
    ws.onerror = function () { try { ws.close(); } catch (e) {} };
  }

  // ------------------------------------------------------ fallback polling
  function poll() {
    if (document.hidden || ZT.live.open || !ZT.api) return;
    ZT.api("/api/v1/notifications/").then(function (r) {
      setCount(r.unread);
      if (lastSeen < 0) { r.items.forEach(function (i) { remember(i.id); }); return; }
      r.items.filter(function (i) { return i.id > lastSeen && !i.is_read; }).slice(0, 3).reverse().forEach(announce);
    }).catch(function () {});
  }
  function startPolling() { if (!pollTimer) pollTimer = setInterval(poll, 8000); }
  function stopPolling() { if (pollTimer) { clearInterval(pollTimer); pollTimer = null; } }

  document.addEventListener("click", function once() {
    if ("Notification" in window && Notification.permission === "default") Notification.requestPermission();
    document.removeEventListener("click", once);
  });
  connect();
})();
