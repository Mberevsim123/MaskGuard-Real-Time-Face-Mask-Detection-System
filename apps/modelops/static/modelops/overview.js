(function () {
  var canvas = document.getElementById("history"); if (!canvas) return;
  var h = JSON.parse(document.getElementById("history-data").textContent || "{}");
  function draw() {
    var acc = h.val_accuracy || [], loss = h.val_loss || [];
    MG.lines(canvas, acc.map(function (_, i) { return String(i + 1); }), [{ values: acc, color: MG.colors.brand }, { values: loss, color: MG.colors.bad, dash: [5, 4] }]);
  }
  draw(); window.addEventListener("resize", draw);
})();
