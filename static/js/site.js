/* Home page: auto-playing hero slider (swipe, arrows, dots, progress), count-up numbers, testimonials, scroll reveal. */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var nav = $("sNav"); window.addEventListener("scroll", function () { nav && nav.classList.toggle("stuck", window.scrollY > 8); }, { passive: true });
  var burger = $("sBurger"), links = $("sLinks");
  if (burger) { burger.onclick = function () { links.classList.toggle("open"); }; links.addEventListener("click", function (e) { if (e.target.tagName === "A") links.classList.remove("open"); }); }

  var slides = [].slice.call(document.querySelectorAll("#slides .slide"));
  if (slides.length) {
    var i = 0, DUR = 6500, t0 = Date.now(), timer = null, paused = false, dots = $("sDots"), bar = $("sBar");
    slides.forEach(function (s, k) { var b = document.createElement("button"); b.setAttribute("aria-label", "Slide " + (k + 1)); b.onclick = function () { go(k); }; dots.appendChild(b); });
    function go(n) {
      slides[i].classList.remove("on"); dots.children[i].classList.remove("on");
      i = (n + slides.length) % slides.length; slides[i].classList.add("on"); dots.children[i].classList.add("on"); t0 = Date.now();
      var bg = slides[i].querySelector(".bgimg"); if (bg) { bg.style.animation = "none"; void bg.offsetWidth; bg.style.animation = ""; }
    }
    go(0);
    (function tick() { if (!paused) { var p = (Date.now() - t0) / DUR; bar.style.width = Math.min(100, p * 100) + "%"; if (p >= 1) go(i + 1); } else t0 = Date.now() - parseFloat(bar.style.width || 0) / 100 * DUR; requestAnimationFrame(tick); })();
    $("sPrev").onclick = function () { go(i - 1); }; $("sNext").onclick = function () { go(i + 1); };
    var hero = document.querySelector(".s-hero"); hero.addEventListener("mouseenter", function () { paused = true; }); hero.addEventListener("mouseleave", function () { paused = false; });
    var sx = 0; hero.addEventListener("touchstart", function (e) { sx = e.touches[0].clientX; }, { passive: true });
    hero.addEventListener("touchend", function (e) { var dx = e.changedTouches[0].clientX - sx; if (Math.abs(dx) > 50) go(i + (dx < 0 ? 1 : -1)); });
    document.addEventListener("keydown", function (e) { if (e.key === "ArrowRight") go(i + 1); if (e.key === "ArrowLeft") go(i - 1); });
  }

  // testimonials
  var tt = [].slice.call(document.querySelectorAll("#tSlider .tt")), tdots = $("tDots");
  if (tt.length) {
    var ti = 0; tt.forEach(function (_, k) { var b = document.createElement("button"); b.onclick = function () { show(k); }; tdots.appendChild(b); });
    function show(n) { tt[ti].classList.remove("on"); tdots.children[ti].classList.remove("on"); ti = (n + tt.length) % tt.length; tt[ti].classList.add("on"); tdots.children[ti].classList.add("on"); }
    show(0); setInterval(function () { show(ti + 1); }, 5500);
  }

  // reveal + count-up
  function countUp(el) {
    var end = +el.dataset.count, suf = el.dataset.suffix || "", t = performance.now();
    (function f(now) { var p = Math.min(1, (now - t) / 1600), e = 1 - Math.pow(1 - p, 3); el.textContent = Math.round(end * e).toLocaleString("en-IN") + suf; if (p < 1) requestAnimationFrame(f); })(t);
  }
  var els = [].slice.call(document.querySelectorAll(".reveal, [data-count]"));
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (en) { en.forEach(function (e) { if (!e.isIntersecting) return; var el = e.target; if (el.dataset.count) countUp(el); else { el.style.transitionDelay = ([].indexOf.call(el.parentNode.children, el) % 4) * 90 + "ms"; el.classList.add("in"); } io.unobserve(el); }); }, { threshold: 0.18 });
    els.forEach(function (el) { io.observe(el); });
  } else els.forEach(function (el) { if (el.dataset.count) el.textContent = el.dataset.count + (el.dataset.suffix || ""); else el.classList.add("in"); });
  // quick card: remember typed places for the booking page
  var go2 = $("qGo"); if (go2) go2.addEventListener("click", function () { try { sessionStorage.setItem("zt_quick", JSON.stringify({ from: $("qFrom").value, to: $("qTo").value })); } catch (e) {} });
})();
