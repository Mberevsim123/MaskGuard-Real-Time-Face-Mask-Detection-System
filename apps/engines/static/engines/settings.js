document.querySelectorAll("[data-test]").forEach(function (btn) {
  btn.addEventListener("click", function () {
    var kind = btn.closest("form").querySelector("[data-result]"), original = btn.textContent;
    btn.disabled = true; btn.textContent = "Testing…"; kind.style.color = ""; kind.textContent = "";
    MG.post(btn.dataset.test).then(function (r) { return r.json(); }).then(function (d) {
      kind.style.color = d.ok ? "var(--ok)" : "var(--bad)";
      kind.textContent = d.ok ? d.message + " (" + d.latency_ms + " ms)" : d.message;
    }).catch(function () { kind.style.color = "var(--bad)"; kind.textContent = "The test request failed."; })
      .finally(function () { btn.disabled = false; btn.textContent = original; });
  });
});
