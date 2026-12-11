window.MGDashboard = (function () {
  function shortDate(iso) { var d = new Date(iso + "T00:00:00"); return d.toLocaleDateString(undefined, { day: "numeric", month: "short" }); }
  function draw(data) {
    var rate = data.compliance.compliance_rate;
    MG.ring(document.getElementById("ring"), rate, rate != null && rate < 0.9 ? MG.colors.warn : MG.colors.ok);
    MG.stackedBars(document.getElementById("trend"), data.trend.map(function (t) { return shortDate(t.date); }),
      data.trend.map(function (t) { return t.masked; }), data.trend.map(function (t) { return t.unmasked; }), [MG.colors.ok, MG.colors.bad]);
    MG.bars(document.getElementById("hourly"), data.hourly_violations.map(function (_, h) { return h + "h"; }), data.hourly_violations, MG.colors.bad);
  }
  function init(url, days) {
    var last = null;
    var load = function () {
      fetch(url + "?days=" + days, { credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } })
        .then(function (r) { return r.json(); }).then(function (d) { last = d; draw(d); });
    };
    load();
    window.addEventListener("resize", function () { if (last) draw(last); });
  }
  return { init: init };
})();
