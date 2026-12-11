/* Input module -> server pipeline -> output module, in the browser.
   One frame is in flight at a time, so a slow engine lowers the frame rate instead of building a backlog. */
(function () {
  var cfg = window.MG_LIVE, $ = function (id) { return document.getElementById(id); };
  var video = $("cam"), view = $("view"), vctx = view.getContext("2d"), grab = document.createElement("canvas"), gctx = grab.getContext("2d"); grab.width = 640; grab.height = 480;
  var state = { stream: null, sessionId: null, running: false, inflight: false, faces: [], frame: null, lastSend: 0, fpsEma: 0, lastDone: 0, fpsSum: 0, fpsN: 0, lastBeep: 0, lastLog: 0 };

  function setBar(kind, text, engine) { var b = $("statusbar"); b.dataset.state = kind; $("status-text").textContent = text; $("status-engine").textContent = engine || ""; }
  function err(msg) { $("error").textContent = msg || ""; }

  function beep() {
    if (!$("sound").checked || Date.now() - state.lastBeep < 3000) return;
    state.lastBeep = Date.now();
    try {
      var ac = state.ac || (state.ac = new (window.AudioContext || window.webkitAudioContext)()), o = ac.createOscillator(), g = ac.createGain();
      o.type = "square"; o.frequency.value = 880; g.gain.value = 0.06; o.connect(g); g.connect(ac.destination); o.start(); o.stop(ac.currentTime + 0.22);
    } catch (e) {}
  }
  function log(text, bad) {
    var ul = $("log"); if (ul.firstElementChild && ul.firstElementChild.classList.contains("muted")) ul.innerHTML = "";
    var li = document.createElement("li"); li.innerHTML = "<span>" + MG.escape(text) + "</span><span class='faint'>" + new Date().toLocaleTimeString() + "</span>";
    if (bad) li.firstChild.style.color = "var(--bad)"; ul.insertBefore(li, ul.firstChild); while (ul.children.length > 30) ul.removeChild(ul.lastChild);
  }

  function render() {
    if (!state.running) return;
    if (video.readyState >= 2) {
      if (view.width !== grab.width || view.height !== grab.height) { view.width = grab.width || 640; view.height = grab.height || 480; }
      vctx.drawImage(video, 0, 0, view.width, view.height);
      var lw = Math.max(2, view.width / 220);
      state.faces.forEach(function (f) {
        var b = f.box; vctx.strokeStyle = f.color; vctx.lineWidth = lw; vctx.strokeRect(b.x, b.y, b.w, b.h);
        var t = f.label_display + " " + Math.round(f.confidence * 100) + "%"; vctx.font = "600 " + Math.max(13, view.width / 46) + "px sans-serif";
        var tw = vctx.measureText(t).width + 12, th = Math.max(20, view.width / 36), ty = Math.max(0, b.y - th);
        vctx.fillStyle = f.color; vctx.fillRect(b.x - lw / 2, ty, tw, th); vctx.fillStyle = "#fff"; vctx.textBaseline = "middle"; vctx.fillText(t, b.x + 5, ty + th / 2);
      });
      maybeSend();
    }
    requestAnimationFrame(render);
  }

  function maybeSend() {
    var now = performance.now();
    if (state.inflight || now - state.lastSend < 1000 / cfg.targetFps) return;
    var w = Math.min(cfg.maxWidth, video.videoWidth), h = Math.round(video.videoHeight * w / video.videoWidth);
    grab.width = w; grab.height = h; gctx.drawImage(video, 0, 0, w, h);
    state.inflight = true; state.lastSend = now;
    grab.toBlob(function (blob) {
      if (!blob || !state.running) { state.inflight = false; return; }
      var fd = new FormData(); fd.append("session_id", state.sessionId); fd.append("frame", blob, "frame.jpg");
      MG.post(cfg.frameUrl, fd).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (res) { state.inflight = false; res.ok ? handle(res.d) : fail(res.d.error || "The server rejected the frame."); })
        .catch(function () { state.inflight = false; fail("Lost connection to the server."); });
    }, "image/jpeg", 0.7);
  }

  function handle(d) {
    err(""); state.faces = d.faces; var done = performance.now();
    if (state.lastDone) { var inst = 1000 / (done - state.lastDone); state.fpsEma = state.fpsEma ? state.fpsEma * 0.85 + inst * 0.15 : inst; state.fpsSum += inst; state.fpsN++; }
    state.lastDone = done;
    $("s-fps").textContent = state.fpsEma.toFixed(1); $("s-lat").textContent = Math.round(d.latency_ms) + " ms";
    $("s-mask").textContent = d.masked; $("s-nomask").textContent = d.unmasked;
    var eng = (d.engine === "local" ? "Local MobileNetV2" : "External API") + (d.fallback_used ? " (fallback)" : "");
    if (d.unmasked > 0) { setBar("alert", d.unmasked + " without a mask", eng); beep(); }
    else if (d.faces.length) setBar("clear", "All " + d.faces.length + " face" + (d.faces.length > 1 ? "s" : "") + " masked", eng);
    else setBar("idle", "No faces in view", eng);
    if (d.alert_logged) log(d.unmasked + " person(s) without a mask recorded", true);
    if (d.notice && Date.now() - state.lastLog > 15000) { state.lastLog = Date.now(); log(d.notice); }
  }
  function fail(msg) { err(msg); setBar("idle", "Detection paused: " + msg); state.faces = []; if (/not available|No detection engine/.test(msg)) { stop(); } }

  function start() {
    err(""); $("start").disabled = true;
    var id = $("camera-select").value, constraints = { video: id ? { deviceId: { exact: id } } : { width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false };
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { err("This browser cannot access the camera. Use HTTPS or localhost."); $("start").disabled = false; return; }
    navigator.mediaDevices.getUserMedia(constraints).then(function (stream) {
      state.stream = stream; video.srcObject = stream; return video.play();
    }).then(function () {
      var fd = new FormData(); fd.append("location", $("location").value);
      return MG.post(cfg.startUrl, fd).then(function (r) { return r.json(); });
    }).then(function (d) {
      state.sessionId = d.session_id; state.running = true; state.faces = []; state.fpsEma = state.fpsSum = state.fpsN = state.lastDone = 0;
      $("idle").hidden = true; $("stop").disabled = false; setBar("idle", "Monitoring started"); log("Session started at " + d.location);
      listCameras(); requestAnimationFrame(render);
    }).catch(function (e) { err(e && e.name === "NotAllowedError" ? "Camera access was blocked. Allow it in the browser address bar and try again." : "Could not start the camera: " + (e && e.message || e)); stop(true); });
  }

  function stop(silent) {
    var id = state.sessionId, fps = state.fpsN ? state.fpsSum / state.fpsN : 0;
    state.running = false; state.sessionId = null;
    if (state.stream) state.stream.getTracks().forEach(function (t) { t.stop(); }); state.stream = null;
    if (id) { var fd = new FormData(); fd.append("avg_fps", fps.toFixed(2)); MG.post(cfg.endUrl.replace(/0\/end\/$/, id + "/end/"), fd).catch(function () {}); if (!silent) log("Session ended (average " + fps.toFixed(1) + " frames/s)"); }
    $("idle").hidden = false; $("start").disabled = false; $("stop").disabled = true; setBar("idle", "Waiting to start"); vctx.clearRect(0, 0, view.width, view.height);
  }

  function listCameras() {
    if (!navigator.mediaDevices.enumerateDevices) return;
    navigator.mediaDevices.enumerateDevices().then(function (list) {
      var sel = $("camera-select"), cur = sel.value; sel.innerHTML = '<option value="">Default camera</option>';
      list.filter(function (d) { return d.kind === "videoinput"; }).forEach(function (d, i) { var o = document.createElement("option"); o.value = d.deviceId; o.textContent = d.label || "Camera " + (i + 1); sel.appendChild(o); });
      sel.value = cur;
    });
  }
  $("start").addEventListener("click", start); $("stop").addEventListener("click", function () { stop(); });
  window.addEventListener("pagehide", function () { if (state.sessionId) { var fd = new FormData(); fd.append("avg_fps", state.fpsN ? state.fpsSum / state.fpsN : 0); fd.append("csrfmiddlewaretoken", MG.csrf()); navigator.sendBeacon && navigator.sendBeacon(cfg.endUrl.replace(/0\/end\/$/, state.sessionId + "/end/"), fd); } });
})();
