/* After a trip: the driver records how the customer paid - Cash (COD) or UPI - and sees the platform fee. */
(function () {
  "use strict";
  function close(bg) { bg.classList.add("out"); setTimeout(function () { bg.remove(); }, 200); }
  ZT.showQR = function (bookingId) {
    ZT.api("/api/v1/bookings/" + bookingId + "/").then(function (b) {
      if (b.payment_status === "paid") { ZT.toast("Payment already recorded"); return; }
      var bg = document.createElement("div"); bg.className = "modal-bg";
      bg.innerHTML = '<div class="modal pay-modal"><div class="muted small">Collect payment · ' + b.code + '</div>' +
        '<div class="pay-amt">' + ZT.fmtMoney(b.final_fare || b.estimated_fare) + '</div>' +
        '<div class="pay-fee small muted">Platform fee (' + b.platform_fee_percent + '%): <b>' + ZT.fmtMoney(b.platform_fee) + '</b> · You earn <b>' + ZT.fmtMoney(b.driver_earning) + '</b></div>' +
        '<p class="small" style="margin:14px 0 8px"><b>How did the customer pay?</b></p>' +
        '<div class="pay-opts"><button class="pay-opt" data-m="cod"><span>💵</span><b>Cash (COD)</b><small>Customer paid cash</small></button>' +
        '<button class="pay-opt" data-m="upi"><span>📲</span><b>UPI</b><small>Show my QR</small></button></div>' +
        '<div id="payBody"></div><button class="btn ghost block" id="payLater" style="margin-top:12px">Later</button></div>';
      document.body.appendChild(bg);
      function done(m) {
        ZT.api("/api/v1/driver/trips/" + b.id + "/" + (m === "cod" ? "pay_cod" : "pay_upi") + "/", { method: "POST" }).then(function () {
          ZT.toast("Payment recorded ✔"); ZT.confetti && ZT.confetti(); close(bg); document.dispatchEvent(new Event("zt:paid"));
        }).catch(function (e) { ZT.toast(e.message, "error"); });
      }
      bg.addEventListener("click", function (e) {
        if (e.target === bg || e.target.id === "payLater") return close(bg);
        var o = e.target.closest(".pay-opt"); if (!o) return;
        bg.querySelectorAll(".pay-opt").forEach(function (x) { x.classList.toggle("on", x === o); });
        if (o.dataset.m === "cod") {
          $b("<button class='btn block lg' id='payOk'>✅ Cash received</button>");
        } else {
          ZT.api("/api/v1/driver/trips/" + b.id + "/payment-qr/").then(function (q) {
            $b((q.available ? '<div class="qr-box">' + (q.image_url ? '<img src="' + q.image_url + '" alt="UPI QR">' : q.svg) + "</div><p class='muted small'>UPI ID: <b>" + (q.upi_id || "see QR") + "</b></p>"
              : "<p class='muted'>No UPI QR saved yet - ask the Admin to add it. You can still mark UPI once paid.</p>") + "<button class='btn block lg' id='payOk'>✅ UPI payment received</button>");
          });
        }
        function $b(html) { var el = bg.querySelector("#payBody"); el.innerHTML = html; el.querySelector("#payOk").onclick = function () { done(o.dataset.m); }; }
      });
    }).catch(function (e) { ZT.toast(e.message, "error"); });
  };
})();
