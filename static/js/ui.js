/* Zip Taxi UI motion layer (Figma skin): ripples, staggered entrances, count-ups, sliding nav indicator,
 * animated charts, filter pills, OTP boxes, availability slider, hero-card parallax, floating light particles. */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); }, $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;

  // 1. staggered entrance for everything inside <main data-stagger>
  $$("[data-stagger]").forEach(function (m) { Array.prototype.forEach.call(m.children, function (c, i) { c.style.setProperty("--i", Math.min(i, 12)); }); });
  $$("form").forEach(function (f) { Array.prototype.forEach.call(f.children, function (c, i) { c.style.setProperty("--i", i); }); });

  // 2. material ripple
  document.addEventListener("pointerdown", function (e) {
    var t = e.target.closest(".btn, .pill, .qa a, .mi, .st, .bk, .dv, .m-ic, .m-back"); if (!t || reduce) return;
    var r = t.getBoundingClientRect(), d = Math.max(r.width, r.height), s = document.createElement("span");
    s.className = "rip"; s.style.cssText = "width:" + d + "px;height:" + d + "px;left:" + (e.clientX - r.left - d / 2) + "px;top:" + (e.clientY - r.top - d / 2) + "px";
    if (getComputedStyle(t).position === "static") t.style.position = "relative"; if (getComputedStyle(t).overflow === "visible") t.style.overflow = "hidden";
    t.appendChild(s); setTimeout(function () { s.remove(); }, 650);
  }, { passive: true });

  // 3. count-up numbers  <span data-count="118" data-prefix="₹">
  function countUp(el) {
    var to = parseFloat(el.dataset.count), pre = el.dataset.prefix || "", pad = parseInt(el.dataset.pad || "0", 10), dec = (el.dataset.count.split(".")[1] || "").length;
    if (reduce || isNaN(to)) { return; }
    var t0 = null, dur = 1100;
    (function step(ts) { if (t0 === null) t0 = ts; var p = Math.min(1, (ts - t0) / dur), e = 1 - Math.pow(1 - p, 4), v = to * e;
      var txt = dec ? v.toFixed(dec) : String(Math.round(v)); if (pad) txt = txt.padStart(pad, "0"); el.textContent = pre + (dec ? txt : (+txt).toLocaleString("en-IN", { minimumIntegerDigits: pad || 1, useGrouping: pad ? false : true })); if (p < 1) requestAnimationFrame(step); })(performance.now());
  }
  // run when visible
  var io = "IntersectionObserver" in window ? new IntersectionObserver(function (en) { en.forEach(function (e) { if (e.isIntersecting) { var el = e.target; io.unobserve(el); if (el.dataset.count !== undefined) countUp(el); if (el.dataset.w) el.style.width = el.dataset.w + "%"; if (el.dataset.dash) el.setAttribute("stroke-dasharray", el.dataset.dash); } }); }, { threshold: 0.2 }) : null;
  $$("[data-count],[data-w],[data-dash]").forEach(function (el) { if (io) io.observe(el); else { if (el.dataset.w) el.style.width = el.dataset.w + "%"; if (el.dataset.dash) el.setAttribute("stroke-dasharray", el.dataset.dash); } });
  window.ZTcountUp = countUp;

  // 4. bottom nav: sliding indicator
  var nav = $("#mnav");
  if (nav) {
    var ind = $(".ind", nav), items = $$("a", nav);
    function place(a) { if (!a || !ind) return; var nr = nav.getBoundingClientRect(), ar = a.getBoundingClientRect(); ind.style.width = Math.min(46, ar.width * 0.55) + "px"; ind.style.transform = "translateX(" + (ar.left - nr.left + ar.width / 2 - Math.min(46, ar.width * 0.55) / 2) + "px)"; }
    var on = items.filter(function (a) { return a.classList.contains("on"); })[0];
    if (on) { ind.style.transition = "none"; place(on); requestAnimationFrame(function () { ind.style.transition = ""; }); }
    window.addEventListener("resize", function () { place(on); });
    items.forEach(function (a) { a.addEventListener("click", function () { place(a); }); });
  }

  // 5. filter pills  .tabs[data-filter-for="#list"] > .pill[data-f="pending"]  ; items need data-status
  $$(".tabs[data-filter-for]").forEach(function (tabs) {
    var list = $(tabs.dataset.filterFor); if (!list) return;
    tabs.addEventListener("click", function (e) {
      var p = e.target.closest(".pill[data-f]"); if (!p) return;
      $$(".pill", tabs).forEach(function (x) { x.classList.toggle("on", x === p); });
      var f = p.dataset.f, n = 0;
      $$("[data-status]", list).forEach(function (it) {
        var show = f === "all" || it.dataset.status.split(" ").indexOf(f) > -1;
        it.classList.toggle("gone", !show); if (show) { it.classList.remove("enter"); void it.offsetWidth; it.style.animationDelay = (n++ * 45) + "ms"; it.classList.add("enter"); }
      });
      var em = $(".empty-f", list); if (em) em.classList.toggle("hide", n > 0);
    });
  });
  // live search for lists  <input data-search-in="#list">
  $$("input[data-search-in]").forEach(function (inp) { inp.addEventListener("input", function () { var q = inp.value.toLowerCase(); $$("[data-text]", $(inp.dataset.searchIn)).forEach(function (it) { it.style.display = it.dataset.text.toLowerCase().indexOf(q) > -1 ? "" : "none"; }); }); });

  // 6. availability slider thumb
  $$(".avail").forEach(function (a) {
    var th = $(".thumb", a), btns = $$("button", a);
    function mv() { var i = Math.max(0, btns.findIndex(function (b) { return b.classList.contains("on"); })); th.style.transform = "translateX(" + (i * 100) + "%)"; }
    mv(); btns.forEach(function (b) { b.addEventListener("click", function () { btns.forEach(function (x) { x.classList.toggle("on", x === b); }); mv(); }); });
    a._mv = mv;
  });

  // 7. password eye
  $$(".eye").forEach(function (b) { b.addEventListener("click", function () { var i = $("input", b.parentNode), show = i.type === "password"; i.type = show ? "text" : "password"; $("use", b).setAttribute("href", show ? "#i-eyeoff" : "#i-eye"); }); });

  // 8. OTP boxes
  $$(".otp").forEach(function (box) {
    var ins = $$("input", box), hid = $("#" + box.dataset.target);
    function sync() { var v = ins.map(function (i) { return i.value; }).join(""); if (hid) hid.value = v; ins.forEach(function (i) { i.classList.toggle("f", !!i.value); }); if (v.length === ins.length && box.dataset.autosubmit) box.closest("form").requestSubmit(); }
    ins.forEach(function (inp, i) {
      inp.addEventListener("input", function () { inp.value = inp.value.replace(/\D/g, "").slice(-1); if (inp.value && ins[i + 1]) ins[i + 1].focus(); sync(); });
      inp.addEventListener("keydown", function (e) { if (e.key === "Backspace" && !inp.value && ins[i - 1]) { ins[i - 1].focus(); ins[i - 1].value = ""; sync(); } });
      inp.addEventListener("paste", function (e) { var d = (e.clipboardData.getData("text") || "").replace(/\D/g, "").slice(0, ins.length); if (!d) return; e.preventDefault(); d.split("").forEach(function (c, k) { ins[k].value = c; }); (ins[Math.min(d.length, ins.length - 1)]).focus(); sync(); });
    });
    if (ins[0]) ins[0].focus();
  });
  var rs = $("#resend");
  if (rs) { var left = 30, t = setInterval(function () { left--; if (left <= 0) { clearInterval(t); rs.innerHTML = '<a href="" class="link" onclick="document.getElementById(\'resendForm\').submit();return false">Resend OTP</a>'; } else rs.textContent = "Resend OTP (" + left + "s)"; }, 1000); }

  // 9. hero parallax + light particles on the login screens
  var hero = $(".hero-auth");
  if (hero && !reduce) {
    var img = $(".hero-img", hero);
    hero.addEventListener("pointermove", function (e) { var r = hero.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5; img.style.translate = (-x * 14) + "px " + (-y * 8) + "px"; });
    var c = document.createElement("canvas"); c.className = "pt"; hero.appendChild(c); var g = c.getContext("2d"), W, H, P = [];
    function sz() { W = c.width = hero.clientWidth; H = c.height = hero.clientHeight; } sz(); window.addEventListener("resize", sz);
    for (var i = 0; i < 40; i++) P.push({ x: Math.random(), y: .3 + Math.random() * .4, r: .6 + Math.random() * 1.8, s: .01 + Math.random() * .04, a: Math.random() * 6.28 });
    (function loop() { g.clearRect(0, 0, W, H); P.forEach(function (p) { p.y += p.s / 60 * .5; p.a += .03; if (p.y > .75) { p.y = .3; p.x = Math.random(); } g.beginPath(); g.fillStyle = "rgba(255,206,110," + (.15 + .35 * Math.abs(Math.sin(p.a))) + ")"; g.arc(p.x * W + Math.sin(p.a) * 6, p.y * H, p.r, 0, 6.283); g.fill(); }); requestAnimationFrame(loop); })();
    var st = $(".streaks", hero); if (st) for (var k = 0; k < 9; k++) { var s = document.createElement("i"); s.style.left = (8 + k * 11) + "%"; s.style.animationDelay = (Math.random() * 2.6) + "s"; s.style.animationDuration = (1.8 + Math.random() * 1.6) + "s"; st.appendChild(s); }
  }

  // 10. bell rings when a notification arrives (app.js dispatches the event)
  document.addEventListener("zt:notification", function () { var b = $("#bell"); if (b) { b.classList.remove("ring"); void b.offsetWidth; b.classList.add("ring"); } });

  // 11. toasts for server flash messages shown on auth screens
  $$(".auth-card .flash").forEach(function (f) { f.style.animation = "shake .4s"; });
})();
