/* Shared helpers: CSRF-aware fetch, alert badge polling. */
window.MG = window.MG || {};
(function (MG) {
  MG.csrf = function () {
    var m = document.querySelector('meta[name="csrf-token"]');
    return m ? m.content : "";
  };
  MG.post = function (url, body) {
    return fetch(url, {
      method: "POST", body: body || new FormData(), credentials: "same-origin",
      headers: { "X-CSRFToken": MG.csrf(), "X-Requested-With": "XMLHttpRequest" },
    });
  };
  MG.escape = function (s) {
    return String(s).replace(/[&<>"']/g, function (c) { return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]; });
  };
  var badge = document.getElementById("alert-badge");
  var summaryUrl = document.body.dataset.alertSummaryUrl;
  if (badge && summaryUrl) {
    var poll = function () {
      fetch(summaryUrl, { credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) { if (d) { badge.textContent = d.open; badge.hidden = d.open === 0; } })
        .catch(function () {});
    };
    setInterval(poll, 15000);
  }
})(window.MG);
