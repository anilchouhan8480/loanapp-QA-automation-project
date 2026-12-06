// LoanPath UI helpers. Everything lives in this file because the Content-Security-Policy blocks inline scripts.
(function () {
  "use strict";

  // Mobile navbar toggle (Bootstrap's JavaScript bundle is not loaded).
  document.querySelectorAll("[data-toggle-nav]").forEach(function (button) {
    button.addEventListener("click", function () {
      var menu = document.getElementById(button.getAttribute("aria-controls"));
      var open = menu.classList.toggle("show");
      button.setAttribute("aria-expanded", String(open));
    });
  });

  // Ask before destructive actions: <form data-confirm="..."> or <button data-confirm="...">.
  document.addEventListener("submit", function (event) {
    var source = event.submitter && event.submitter.dataset.confirm ? event.submitter : event.target;
    var message = source.dataset ? source.dataset.confirm : null;
    if (message && !window.confirm(message)) {
      event.preventDefault();
    }
  });

  var rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });

  // Loan page: poll the status every second and reload when it changes.
  var badge = document.querySelector("[data-poll-url]");
  if (badge) {
    var initialStatus = badge.dataset.status;
    var timer = window.setInterval(function () {
      fetch(badge.dataset.pollUrl, { headers: { Accept: "application/json" }, credentials: "same-origin" })
        .then(function (response) { return response.ok ? response.json() : null; })
        .then(function (data) {
          if (data && data.status !== initialStatus) {
            window.clearInterval(timer);
            window.location.reload();
          }
        })
        .catch(function () { /* network blip: try again on the next tick */ });
    }, 1000);
  }

  // Apply form: live EMI preview. Answers to older requests are ignored, because they can arrive late.
  var form = document.querySelector("[data-emi-preview]");
  if (form) {
    var output = form.querySelector("[data-testid='emi-preview']");
    var latest = 0;
    var debounce;
    var update = function () {
      var amount = form.elements.amount.value;
      var tenure = form.elements.tenure_months.value;
      if (!amount || !tenure) {
        output.textContent = "\u2014";
        return;
      }
      var request = ++latest;
      var query = new URLSearchParams({ product: form.elements.product.value, amount: amount, tenure_months: tenure });
      fetch("/api/emi?" + query.toString(), { headers: { Accept: "application/json" } })
        .then(function (response) {
          return response.json().then(function (body) { return { ok: response.ok, body: body }; });
        })
        .then(function (result) {
          if (request !== latest) return;
          output.textContent = result.ok
            ? rupees.format(Number(result.body.emi)) + " per month"
            : "Check the amount and tenure for this product";
        })
        .catch(function () {
          if (request === latest) output.textContent = "\u2014";
        });
    };
    form.addEventListener("input", function () {
      window.clearTimeout(debounce);
      debounce = window.setTimeout(update, 250);
    });
    update();
  }
})();
