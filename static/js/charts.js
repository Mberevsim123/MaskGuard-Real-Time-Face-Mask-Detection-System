/* Dependency-free canvas charts so the dashboard works fully offline. */
window.MG = window.MG || {};
(function (MG) {
  var C = { ink: "#15242F", soft: "#4B5F6E", grid: "#E3E9ED", ok: "#1E8E5A", bad: "#D6322F", brand: "#1D5C96", warn: "#A66A00" };
  function setup(canvas) {
    var dpr = window.devicePixelRatio || 1, r = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, Math.round(r.width * dpr)); canvas.height = Math.max(1, Math.round(r.height * dpr));
    var ctx = canvas.getContext("2d"); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.font = '12px "Public Sans", system-ui, sans-serif';
    return { ctx: ctx, w: r.width, h: r.height };
  }
  function niceMax(v) { if (v <= 5) return 5; var p = Math.pow(10, Math.floor(Math.log10(v))); return Math.ceil(v / p) * p; }
  function axes(ctx, w, h, pad, max, ticks) {
    ctx.strokeStyle = C.grid; ctx.fillStyle = C.soft; ctx.lineWidth = 1; ctx.textAlign = "right"; ctx.textBaseline = "middle";
    for (var i = 0; i <= ticks; i++) {
      var y = pad.t + (h - pad.t - pad.b) * (1 - i / ticks);
      ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
      ctx.fillText(Math.round(max * i / ticks), pad.l - 8, y);
    }
  }
  function empty(ctx, w, h, msg) { ctx.fillStyle = C.soft; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(msg, w / 2, h / 2); }

  MG.ring = function (canvas, value, color) {
    var s = setup(canvas), ctx = s.ctx, cx = s.w / 2, cy = s.h / 2, r = Math.min(cx, cy) - 10, lw = 16;
    ctx.clearRect(0, 0, s.w, s.h); ctx.lineWidth = lw; ctx.lineCap = "round";
    ctx.strokeStyle = C.grid; ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
    if (value != null) {
      ctx.strokeStyle = color || C.ok; ctx.beginPath(); ctx.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.max(0.004, value)); ctx.stroke();
    }
    ctx.fillStyle = C.ink; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.font = '650 34px "Public Sans", system-ui, sans-serif';
    ctx.fillText(value == null ? "–" : (value * 100).toFixed(1) + "%", cx, cy - 4);
    ctx.font = '13px "Public Sans", system-ui, sans-serif'; ctx.fillStyle = C.soft; ctx.fillText("masked", cx, cy + 22);
  };

  MG.stackedBars = function (canvas, labels, a, b, colors) {
    var s = setup(canvas), ctx = s.ctx, pad = { l: 36, r: 8, t: 10, b: 26 };
    ctx.clearRect(0, 0, s.w, s.h);
    var totals = a.map(function (v, i) { return v + b[i]; }), max = niceMax(Math.max.apply(null, totals.concat([1])));
    if (!totals.some(Boolean)) { empty(ctx, s.w, s.h, "No detections in this period yet"); return; }
    axes(ctx, s.w, s.h, pad, max, 4);
    var n = labels.length, slot = (s.w - pad.l - pad.r) / n, bw = Math.max(4, slot * 0.62), ch = s.h - pad.t - pad.b;
    labels.forEach(function (lab, i) {
      var x = pad.l + slot * i + (slot - bw) / 2, h1 = ch * a[i] / max, h2 = ch * b[i] / max, base = pad.t + ch;
      ctx.fillStyle = colors[0]; ctx.fillRect(x, base - h1, bw, h1);
      ctx.fillStyle = colors[1]; ctx.fillRect(x, base - h1 - h2, bw, h2);
      if (n <= 14 || i % Math.ceil(n / 10) === 0) { ctx.fillStyle = C.soft; ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillText(lab, x + bw / 2, base + 7); }
    });
  };

  MG.bars = function (canvas, labels, values, color) {
    var s = setup(canvas), ctx = s.ctx, pad = { l: 30, r: 6, t: 10, b: 24 };
    ctx.clearRect(0, 0, s.w, s.h);
    var max = niceMax(Math.max.apply(null, values.concat([1])));
    if (!values.some(Boolean)) { empty(ctx, s.w, s.h, "No unmasked faces in this period"); return; }
    axes(ctx, s.w, s.h, pad, max, 4);
    var slot = (s.w - pad.l - pad.r) / values.length, bw = Math.max(3, slot * 0.7), ch = s.h - pad.t - pad.b;
    values.forEach(function (v, i) {
      var x = pad.l + slot * i + (slot - bw) / 2, h = ch * v / max;
      ctx.fillStyle = color; ctx.fillRect(x, pad.t + ch - h, bw, h);
      if (i % 3 === 0) { ctx.fillStyle = C.soft; ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.fillText(labels[i], x + bw / 2, pad.t + ch + 7); }
    });
  };

  MG.lines = function (canvas, xlabels, series) {
    var s = setup(canvas), ctx = s.ctx, pad = { l: 40, r: 10, t: 10, b: 26 };
    ctx.clearRect(0, 0, s.w, s.h);
    var all = [].concat.apply([], series.map(function (d) { return d.values; }));
    if (!all.length) { empty(ctx, s.w, s.h, "No training history yet"); return; }
    var max = Math.max.apply(null, all.concat([0.0001])), top = max <= 1.05 ? Math.max(1, Math.ceil(max * 10) / 10) : niceMax(max);
    axes(ctx, s.w, s.h, pad, top, 4);
    var n = xlabels.length, cw = s.w - pad.l - pad.r, ch = s.h - pad.t - pad.b;
    series.forEach(function (d) {
      ctx.strokeStyle = d.color; ctx.lineWidth = 2; ctx.setLineDash(d.dash || []); ctx.beginPath();
      d.values.forEach(function (v, i) { var x = pad.l + (n === 1 ? cw / 2 : cw * i / (n - 1)), y = pad.t + ch * (1 - v / top); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
      ctx.stroke(); ctx.setLineDash([]);
    });
    ctx.fillStyle = C.soft; ctx.textAlign = "center"; ctx.textBaseline = "top";
    xlabels.forEach(function (lab, i) { if (n <= 12 || i % Math.ceil(n / 10) === 0) ctx.fillText(lab, pad.l + (n === 1 ? cw / 2 : cw * i / (n - 1)), pad.t + ch + 7); });
  };
  MG.colors = C;
})(window.MG);
