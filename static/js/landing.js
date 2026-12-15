/* Landing page motion: mouse/gyro parallax on the city scene, scroll-reveal sections, drifting rain-light particles. */
(function () {
  "use strict";
  var hero = document.querySelector(".hero"), scene = document.querySelector(".hero .scene svg");
  if (hero && scene && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    var layers = [[".par-far", 8], [".par-near", 16], [".route-art", 22], [".taxi-main", 30]].map(function (l) { return [scene.querySelector(l[0]), l[1]]; });
    var tx = 0, ty = 0, cx = 0, cy = 0;
    function aim(x, y) { tx = x; ty = y; }
    hero.addEventListener("mousemove", function (e) { var r = hero.getBoundingClientRect(); aim((e.clientX - r.left) / r.width - 0.5, (e.clientY - r.top) / r.height - 0.5); });
    window.addEventListener("deviceorientation", function (e) { if (e.gamma != null) aim(Math.max(-0.5, Math.min(0.5, e.gamma / 60)), Math.max(-0.5, Math.min(0.5, (e.beta - 45) / 90))); });
    (function loop() {
      cx += (tx - cx) * 0.06; cy += (ty - cy) * 0.06;
      layers.forEach(function (l) { if (l[0]) l[0].style.translate = (-cx * l[1]).toFixed(2) + "px " + (-cy * l[1] * 0.5).toFixed(2) + "px"; });
      requestAnimationFrame(loop);
    })();
  }
  // floating light particles over the hero
  if (hero) {
    var c = document.createElement("canvas"); c.className = "l-particles"; hero.appendChild(c);
    var g = c.getContext("2d"), P = [], W, H;
    function size() { W = c.width = hero.clientWidth; H = c.height = hero.clientHeight; }
    size(); window.addEventListener("resize", size);
    for (var i = 0; i < 46; i++) P.push({ x: Math.random(), y: Math.random(), r: 0.6 + Math.random() * 1.8, s: 0.02 + Math.random() * 0.05, a: Math.random() * 6.28 });
    (function draw() {
      g.clearRect(0, 0, W, H);
      P.forEach(function (p) {
        p.y -= p.s / 60; p.a += 0.02; if (p.y < -0.02) { p.y = 1.02; p.x = Math.random(); }
        g.beginPath(); g.fillStyle = "rgba(255,212,90," + (0.25 + 0.35 * Math.sin(p.a)) + ")";
        g.arc(p.x * W + Math.sin(p.a) * 8, p.y * H, p.r, 0, 6.283); g.fill();
      });
      requestAnimationFrame(draw);
    })();
  }
  // scroll reveal
  var els = document.querySelectorAll(".feat .f, .steps .s, .roles .r, .section h2, .section .sub");
  els.forEach(function (el, i) { el.classList.add("reveal"); el.style.transitionDelay = (i % 4) * 90 + "ms"; });
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (en) { en.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }); }, { threshold: 0.15 });
    els.forEach(function (el) { io.observe(el); });
  } else els.forEach(function (el) { el.classList.add("in"); });
})();
