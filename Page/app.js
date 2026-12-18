(() => {
  "use strict";

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $ = (id) => document.getElementById(id);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  let speedFactor = 1;                       // scaled by the Settings panel
  const wait = (ms) => sleep(reduceMotion ? 0 : ms * speedFactor);
  let rainOn = true;
  const SEV = ["trivial", "easy", "moderate", "hard", "fortified"];

  const state = {
    targets: [],
    methods: {},
    methodOrder: [],
    selectedId: null,
    breached: new Set(),
    busy: false,
    radarDots: [],
  };

  // ------------------------------------------------------------------ helpers
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function nowStamp() {
    return new Intl.DateTimeFormat("en-GB", {
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
    }).format(new Date());
  }
  function log(message, kind = "") {
    const box = $("log");
    if (!box) return;
    const p = el("p");
    p.append(el("span", "ts", nowStamp() + " "));
    p.append(el("span", kind, message));
    box.append(p);
    while (box.children.length > 60) box.firstElementChild.remove();
    box.scrollTop = box.scrollHeight;
  }

  // -------------------------------------------------------------- matrix rain
  function startRain() {
    if (reduceMotion) return;
    const canvas = $("rain");
    const ctx = canvas.getContext("2d");
    const glyphs = "アカサタナハマヤラワ0123456789ABCDEF<>/\\|=+*".split("");
    let cols = [], w = 0, h = 0, fontSize = 16;

    function resize() {
      w = canvas.width = window.innerWidth;
      h = canvas.height = window.innerHeight;
      fontSize = w < 600 ? 13 : 16;
      cols = new Array(Math.ceil(w / fontSize)).fill(0).map(() => Math.random() * -40);
    }
    resize();
    window.addEventListener("resize", resize);

    let last = 0;
    function frame(t) {
      requestAnimationFrame(frame);
      if (!rainOn) return;
      if (t - last < 55) return;
      last = t;
      ctx.fillStyle = "rgba(7, 26, 29, 0.20)";
      ctx.fillRect(0, 0, w, h);
      ctx.font = fontSize + "px monospace";
      for (let i = 0; i < cols.length; i++) {
        const x = i * fontSize;
        const y = cols[i] * fontSize;
        ctx.fillStyle = Math.random() < 0.08 ? "#8bbb92" : "#2a835f";
        ctx.fillText(glyphs[(Math.random() * glyphs.length) | 0], x, y);
        if (y > h && Math.random() > 0.975) cols[i] = 0;
        else cols[i] += 1;
      }
    }
    requestAnimationFrame(frame);
  }

  // --------------------------------------------------------------------- boot
  async function runBoot() {
    const stream = $("bootStream");
    const lines = [
      ["> initializing kernel modules ................ ", "ok", "OK"],
      ["> loading wireless drivers (mon0) ............. ", "ok", "OK"],
      ["> mounting /lab/sandbox ....................... ", "ok", "OK"],
      ["> arming SIMULATION guard (no real targets) .. ", "b", "SAFE"],
      ["> calibrating proximity radar ................ ", "ok", "OK"],
      ["> ready.", "", ""],
    ];
    if (reduceMotion) { $("boot").classList.add("done"); return; }
    for (const [text, cls, tail] of lines) {
      const row = document.createElement("span");
      row.textContent = text;
      if (tail) { const s = el("span", cls, tail); row.append(s); }
      stream.append(row, document.createTextNode("\n"));
      await sleep(260);
    }
    await sleep(500);
    $("boot").classList.add("done");
  }

  // ------------------------------------------------------------------- clock
  function startClock() {
    const tick = () => {
      const now = nowStamp();
      for (const id of ["clock", "startClock", "webClock", "devClock"]) {
        const n = $(id); if (n) n.textContent = now;
      }
    };
    tick();
    setInterval(tick, 1000);
  }

  // ----------------------------------------------------------- system vitals
  async function pollStats() {
    try {
      const r = await fetch("/api/stats", { cache: "no-store" });
      if (!r.ok) throw new Error();
      const s = (await r.json()).system;
      $("mCpu").textContent = s.cpu_percent.toFixed(0) + "%";
      $("mMem").textContent = s.memory_percent.toFixed(0) + "%";
      const link = $("mLink");
      link.textContent = "ONLINE"; link.className = "ok";
    } catch {
      const link = $("mLink");
      link.textContent = "OFFLINE"; link.className = "bad";
    }
  }

  // ------------------------------------------------------------ signal bars
  function signalBars(signal) {
    const wrap = el("span", "bars");
    wrap.setAttribute("aria-hidden", "true");
    const level = signal == null ? 0 : Math.ceil(signal / 25);
    for (let i = 1; i <= 4; i++) {
      const b = el("i");
      if (i <= level) b.className = "on";
      wrap.append(b);
    }
    return wrap;
  }

  // --------------------------------------------------------------- scanning
  async function scan() {
    if (state.busy) return;
    const btn = $("scanBtn");
    btn.disabled = true;
    $("targetsStatus").textContent = "SCANNING…";
    log("initiating passive scan of nearby access points", "b");
    try {
      const r = await fetch("/api/targets", { cache: "no-store" });
      const data = await r.json();
      if (!data.ok) throw new Error(data.error || "scan failed");
      state.targets = data.targets;
      state.methods = data.methods;
      state.methodOrder = data.method_order;
      $("targetsStatus").textContent = data.targets.length + " TARGETS";
      log(`scan complete — ${data.targets.length} targets acquired`, "ok");
      renderTargets();
      renderVuln();
      buildRadarDots();
      // keep current selection if still present, else clear
      if (state.selectedId && !state.targets.some((t) => t.id === state.selectedId)) {
        state.selectedId = null;
      }
      renderConsole();
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      $("targetsStatus").textContent = "SCAN FAILED";
      $("targetList").replaceChildren(el("li", "empty", "Scan unavailable: " + msg));
      log("scan failed: " + msg, "r");
    } finally {
      btn.disabled = false;
    }
  }

  function lockLabel(t) {
    if (t.public) return "OPEN";
    return (t.authentication || "SECURED").toUpperCase();
  }

  // -------------------------------------------------------- render: targets
  function renderTargets() {
    const list = $("targetList");
    list.replaceChildren();
    if (!state.targets.length) {
      list.append(el("li", "empty", "No networks found."));
      return;
    }
    for (const t of state.targets) {
      const li = el("li");
      const btn = el("button", "target");
      btn.type = "button";
      if (t.id === state.selectedId) btn.classList.add("selected");
      if (state.breached.has(t.id)) btn.classList.add("breached");
      if (t.connected) btn.classList.add("connected");

      const sev = el("span", `target-sev bg-${t.difficulty}`);
      const main = el("span", "target-main");
      const name = el("span", "target-name");
      name.append(document.createTextNode(t.ssid || "(hidden)"));
      name.append(el("span", "lock", "  " + lockLabel(t)));
      const sub = el("span", "target-sub");
      sub.append(el("span", "tag", t.category.toUpperCase()));
      if (t.wps_enabled) sub.append(el("span", "tag wps", "WPS ON"));
      if (t.distance_m != null) sub.append(el("span", "tag", "~" + t.distance_m + "m"));
      if (state.breached.has(t.id)) sub.append(el("span", "tag", "✓ BREACHED"));
      main.append(name, sub);

      const right = el("span", "target-right");
      right.append(el("span", `target-score sev-${t.difficulty}`, String(t.vuln_score)));
      right.append(signalBars(t.signal));

      btn.append(sev, main, right);
      btn.addEventListener("click", () => selectTarget(t.id));
      li.append(btn);
      list.append(li);
    }
  }

  // ----------------------------------------------------- render: vuln chart
  function renderVuln() {
    const chart = $("vulnChart");
    chart.replaceChildren();
    if (!state.targets.length) {
      chart.append(el("p", "empty", "No data yet."));
      return;
    }
    for (const t of state.targets) {
      const row = el("button", "vuln-row");
      row.type = "button";
      if (t.id === state.selectedId) row.classList.add("selected");
      row.append(el("span", "vuln-name", t.ssid || "(hidden)"));
      const track = el("span", "vuln-track");
      const fill = el("span", `vuln-fill bg-${t.difficulty}`);
      track.append(fill);
      row.append(track);
      row.append(el("span", `vuln-meta sev-${t.difficulty}`, `${t.vuln_score} · ${t.difficulty.toUpperCase()}`));
      row.addEventListener("click", () => selectTarget(t.id));
      chart.append(row);
      requestAnimationFrame(() => { fill.style.width = t.vuln_score + "%"; });
    }
  }

  // ------------------------------------------------------------ select + head
  function selectTarget(id) {
    state.selectedId = id;
    renderTargets();
    renderVuln();
    renderConsole();
    const t = state.targets.find((x) => x.id === id);
    if (t) log(`target locked: ${t.ssid || "(hidden)"} [score ${t.vuln_score}]`, "b");
  }

  function renderConsole() {
    const head = $("targetHead");
    const grid = $("methodGrid");
    const t = state.targets.find((x) => x.id === state.selectedId);
    head.replaceChildren();
    grid.replaceChildren();
    $("result").hidden = true;
    $("defense").hidden = true;

    if (!t) {
      $("consoleStatus").textContent = "NO TARGET";
      head.append(el("p", "pick-hint", "Select a target from the list or radar to begin."));
      $("terminal").replaceChildren(el("span", "t-dim", "// attack output will appear here"));
      return;
    }
    $("consoleStatus").textContent = (t.ssid || "(hidden)").toUpperCase();

    const top = el("div", "th-top");
    top.append(el("span", "th-name", t.ssid || "(hidden network)"));
    top.append(el("span", `th-badge sev-${t.difficulty}`, t.difficulty.toUpperCase()));
    if (state.breached.has(t.id)) top.append(el("span", "th-badge sev-fortified", "✓ BREACHED"));
    head.append(top);

    const g = el("div", "th-grid");
    const ap = (t.access_points && t.access_points[0]) || {};
    const rows = [
      ["Security", (t.authentication || "—") + (t.encryption ? " / " + t.encryption : "")],
      ["Vulnerability", t.vuln_score + " / 100"],
      ["WPS", t.wps_enabled ? "ENABLED (risk)" : "disabled"],
      ["Signal", t.signal != null ? t.signal + "%" : "—"],
      ["Est. distance", t.distance_m != null ? "~" + t.distance_m + " m" : "—"],
      ["Band / ch", (t.bands.join("+") || "—") + (ap.channel ? " · ch " + ap.channel : "")],
      ["BSSID", ap.bssid || "—"],
    ];
    if (t.connection && t.connection.ip_address) {
      rows.push(["This PC's IP", t.connection.ip_address]);
      rows.push(["Gateway", t.connection.gateway || "—"]);
    }
    for (const [k, v] of rows) {
      const cell = el("div");
      cell.append(el("span", null, k + ": "));
      cell.append(el("b", null, v));
      g.append(cell);
    }
    head.append(g);

    // method buttons
    for (const key of state.methodOrder) {
      const meta = state.methods[key];
      const spec = t.attacks[key] || { viable: false, reason: "Not applicable." };
      const btn = el("button", "method" + (spec.viable ? " viable" : ""));
      btn.type = "button";
      btn.disabled = !spec.viable || state.busy;
      btn.append(el("div", "method-name", meta.name));
      btn.append(el("div", "method-tag " + (spec.viable ? "go" : "no"), spec.viable ? "▶ LAUNCH" : "✕ BLOCKED"));
      btn.append(el("div", "method-reason", spec.reason));
      if (spec.viable) btn.addEventListener("click", () => launchAttack(t, key));
      grid.append(btn);
    }
  }

  const CANDIDATES = ["123456", "admin", "qwerty", "iloveyou", "letmein", "password1",
    "hunter2", "baseball", "dragon99", "sunshine", "superman", "welcome1", "monkey12",
    "trustno1", "shadow77", "master01", "football", "starwars", "passw0rd", "p@ssw0rd"];

  // Entry point from a method button: hand off to the interactive stage.
  function launchAttack(t, key) {
    if (state.busy) return;
    openStage(t, key);
  }

  // Record the outcome in the console + mission log (called once, at reveal time).
  function commitOutcome(t, key, result) {
    const meta = state.methods[key];
    if (result.success && result.secret) {
      state.breached.add(t.id);
      log(`ACCESS GRANTED — ${t.ssid || "(hidden)"} passphrase recovered (simulated)`, "ok");
    } else if (result.success && result.loot) {
      state.breached.add(t.id);
      log(`traffic intercepted on ${t.ssid || "(hidden)"} (simulated)`, "b");
    } else {
      log(`attack failed on ${t.ssid || "(hidden)"}: ${meta.name}`, "r");
    }
    $("mBreached").textContent = `${state.breached.size} / ${state.targets.length}`;
  }

  // Build a result + defense pair of cards into the given containers (no side effects).
  function buildRevealInto(resultBox, defBox, t, key, result) {
    const meta = state.methods[key];
    resultBox.hidden = false;
    resultBox.replaceChildren();
    if (result.success && result.secret) {
      resultBox.className = "result win";
      resultBox.append(el("h4", "sev-fortified", "▓ ACCESS GRANTED"));
      resultBox.append(document.createTextNode("Recovered Wi-Fi passphrase for " + (t.ssid || "target") + ":"));
      resultBox.append(document.createElement("br"));
      resultBox.append(el("span", "loot-pw", result.secret));
      resultBox.append(el("p", "fake-note", "This password is randomly fabricated by the simulator — it is NOT this network's real key."));
    } else if (result.success && result.loot) {
      resultBox.className = "result loot";
      resultBox.append(el("h4", "sev-hard", "▓ TRAFFIC INTERCEPTED"));
      resultBox.append(document.createTextNode(key === "krack"
        ? "Traffic decrypted. No password is revealed — but everything on the link is now readable:"
        : "Captured plaintext from the open network:"));
      const pre = el("pre");
      pre.textContent = (result.loot || []).join("\n");
      resultBox.append(pre);
      resultBox.append(el("p", "fake-note", "Simulated capture — no real traffic was intercepted."));
    } else {
      resultBox.className = "result fail";
      resultBox.append(el("h4", "sev-easy", "✕ ATTACK FAILED"));
      resultBox.append(el("p", null, result.reason || "The attack did not succeed against this target."));
    }
    defBox.hidden = false;
    defBox.replaceChildren();
    defBox.append(el("h4", null, "⛉ DEFENSE · " + meta.name));
    defBox.append(el("p", null, result.defense || meta.defense));
  }

  // ================================================================ STAGE
  // A full-screen terminal the player drives by typing the real tool commands.
  const stage = { t: null, key: null, result: null, steps: [], idx: 0, busy: false, vis: null };

  function sterm() { return $("stageTerm"); }
  function sprint(text, cls) {
    const span = el("span", cls || "");
    span.textContent = (text == null ? "" : text) + "\n";
    sterm().append(span);
    sterm().scrollTop = sterm().scrollHeight;
  }
  async function stype(text, cls, delay) {
    sprint(text, cls);
    await wait(delay != null ? delay : 140);
  }

  async function openStage(t, key) {
    stage.t = t; stage.key = key; stage.idx = 0; stage.busy = true; stage.result = null;
    const meta = state.methods[key];
    const ap = (t.access_points && t.access_points[0]) || {};
    $("stageTitle").textContent = meta.name;
    $("stageTarget").textContent = `» ${t.ssid || "(hidden)"} · ${ap.bssid || "??"}`;
    $("stageFoot").replaceChildren();
    sterm().replaceChildren();
    $("stageCmd").value = "";
    $("stageCmd").disabled = true;
    $("stage").hidden = false;
    document.body.classList.add("stage-open");
    log(`entering attack stage: ${meta.name} on ${t.ssid || "(hidden)"}`, "a");

    // Pre-fetch the server's verdict (revealed only after the final command).
    try {
      const url = `/api/attack?id=${encodeURIComponent(t.id)}&method=${encodeURIComponent(key)}`;
      stage.result = await (await fetch(url, { cache: "no-store" })).json();
      if (!stage.result.ok) throw new Error(stage.result.error || "attack error");
    } catch (e) {
      sprint("[x] " + (e.message || e), "t-r");
      stage.busy = false; return;
    }

    stage.vis = buildVisuals(t, key);
    stage.steps = buildSteps(t, key, stage.result);
    renderSteps();

    sprint(`loading ${meta.name} toolkit …`, "t-dim");
    sprint(`target  : ${t.ssid || "(hidden)"} (${ap.bssid || "??"})`, "t-b");
    sprint(`channel : ${ap.channel || "?"}   band: ${t.bands.join("+") || "?"}   signal: ${t.signal ?? "?"}%`, "t-dim");
    sprint("");
    sprint("Follow the MISSION STEPS on the right. Type each command, then press Enter.", "t-a");
    sprint("(Type 'help' for the current step, 'exit' to abort.)", "t-dim");
    sprint("");
    stage.busy = false;
    $("stageCmd").disabled = false;
    $("stageCmd").focus();
  }

  function closeStage() {
    $("stage").hidden = true;
    document.body.classList.remove("stage-open");
    if (stage.vis && stage.vis.stop) stage.vis.stop();
    stage.vis = null;
    // reflect the latest breached state in the console
    renderTargets(); renderVuln(); renderConsole();
  }

  function renderSteps() {
    const ol = $("stageSteps");
    ol.replaceChildren();
    stage.steps.forEach((s, i) => {
      const li = el("li", "step-item");
      if (i < stage.idx) li.classList.add("done");
      else if (i === stage.idx) li.classList.add("current");
      const mark = i < stage.idx ? "✓" : (i === stage.idx ? "▶" : "·");
      li.append(el("span", "step-mark", mark));
      const body = el("span", "step-body");
      body.append(el("span", "step-label", s.label));
      body.append(el("code", "step-cmd", s.cmd));
      li.append(body);
      li.addEventListener("click", () => {
        if (stage.busy) return;
        $("stageCmd").value = s.cmd;
        $("stageCmd").focus();
      });
      ol.append(li);
    });
  }

  async function handleStageCommand(raw) {
    if (stage.busy) return;
    const input = (raw || "").trim();
    sprint($("stagePrompt").textContent + " " + raw, "t-dim");
    if (!input) return;
    const low = input.toLowerCase();
    if (low === "clear") { sterm().replaceChildren(); return; }
    if (low === "exit" || low === "abort" || low === "quit") { closeStage(); return; }
    if (stage.idx >= stage.steps.length) {
      sprint("attack complete — type 'exit' to return to the console.", "t-dim");
      return;
    }
    const step = stage.steps[stage.idx];
    if (low === "help") {
      sprint("next step: " + step.label, "t-b");
      sprint("  command: " + step.cmd, "t-a");
      return;
    }
    if (!step.match.test(input)) {
      sprint("command not valid for this step.", "t-r");
      sprint("  expected: " + step.cmd + "   (or type 'help')", "t-dim");
      return;
    }
    stage.busy = true;
    $("stageCmd").disabled = true;
    try {
      await step.run(stageCtx());
    } catch (e) {
      sprint("[x] " + (e.message || e), "t-r");
    }
    stage.idx += 1;
    renderSteps();
    stage.busy = false;
    $("stageCmd").disabled = false;
    if (stage.idx >= stage.steps.length) revealStage();
    $("stageCmd").focus();
  }

  function stageCtx() {
    return { t: stage.t, key: stage.key, result: stage.result, vis: stage.vis,
             print: sprint, type: stype, wait };
  }

  function revealStage() {
    const t = stage.t, key = stage.key, result = stage.result;
    commitOutcome(t, key, result);
    // stage footer reveal
    const foot = $("stageFoot");
    foot.replaceChildren();
    const rbox = el("div"), dbox = el("div");
    buildRevealInto(rbox, dbox, t, key, result);
    foot.append(rbox, dbox);
    const back = el("button", "btn stage-return", "◄ RETURN TO CONSOLE");
    back.type = "button";
    back.addEventListener("click", closeStage);
    foot.append(back);
    foot.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "end" });
    $("stagePrompt").textContent = "root@lab:~# (done)";
  }

  // --------------------------------------------------- stage visual panels
  function vcard(title, extraClass) {
    const card = el("div", "vcard" + (extraClass ? " " + extraClass : ""));
    card.append(el("div", "vcard-h", title));
    const body = el("div", "vcard-b");
    card.append(body);
    return { card, body };
  }
  function vrow(body, label, val) {
    const row = el("div", "vrow");
    row.append(el("span", "vrow-k", label));
    const v = el("span", "vrow-v", val != null ? val : "—");
    row.append(v);
    body.append(row);
    return (nv, cls) => { v.textContent = nv; if (cls) v.className = "vrow-v " + cls; };
  }
  function vbar(body, label) {
    const row = el("div", "vmeter");
    if (label) row.append(el("div", "vmeter-k", label));
    const track = el("div", "vmeter-track");
    const fill = el("div", "vmeter-fill");
    track.append(fill); row.append(track);
    body.append(row);
    return (pct, cls) => { fill.style.width = Math.max(0, Math.min(100, pct)) + "%"; if (cls) fill.className = "vmeter-fill " + cls; };
  }

  function buildVisuals(t, key) {
    const host = $("stageVisuals");
    host.replaceChildren();
    const ap = (t.access_points && t.access_points[0]) || {};
    const vis = {};

    const tgt = vcard("TARGET LOCK");
    vrow(tgt.body, "SSID", t.ssid || "(hidden)");
    vrow(tgt.body, "BSSID", ap.bssid || "—");
    vrow(tgt.body, "Channel", ap.channel || "—");
    vrow(tgt.body, "Security", (t.authentication || "—"));
    vrow(tgt.body, "Signal", (t.signal ?? "?") + "%");
    host.append(tgt.card);

    const ifc = vcard("INTERFACE");
    const ifState = vrow(ifc.body, "wlan0", "managed");
    vis.setMonitor = () => ifState("mon0 ▸ MONITOR", "ok");
    host.append(ifc.card);

    if (key === "brute_force") {
      const hs = vcard("WPA HANDSHAKE");
      const hsState = vrow(hs.body, "status", "waiting");
      const hsBar = vbar(hs.body, "capture");
      host.append(hs.card);
      vis.handshake = (pct, txt, cls) => { hsBar(pct); if (txt) hsState(txt, cls); };

      const ck = vcard("DICTIONARY CRACK");
      const ckKeys = vrow(ck.body, "keys tested", "0");
      const ckRate = vrow(ck.body, "rate", "0 k/s");
      const ckCand = vrow(ck.body, "current", "—");
      const ckBar = vbar(ck.body, "wordlist");
      host.append(ck.card);
      vis.crack = (pct, keys, rate, cand) => {
        ckBar(pct); ckKeys(keys); ckRate(rate); if (cand) ckCand(cand, "b");
      };
    } else if (key === "wps_pin") {
      const pin = vcard("WPS PIN");
      const cells = el("div", "pin-cells");
      const digits = [];
      for (let i = 0; i < 8; i++) { const c = el("span", "pin-cell", "·"); digits.push(c); cells.append(c); }
      pin.body.append(cells);
      const att = vrow(pin.body, "attempts", "0");
      host.append(pin.card);
      vis.setPin = (str, attempts) => {
        for (let i = 0; i < 8; i++) {
          digits[i].textContent = str[i] || "·";
          digits[i].classList.toggle("locked", i < str.length);
        }
        if (attempts != null) att(attempts.toLocaleString());
      };
    } else if (key === "evil_twin") {
      const tw = vcard("ROGUE AP (TWIN)");
      const twState = vrow(tw.body, "beacon", "off");
      const twClients = vrow(tw.body, "victims", "0");
      host.append(tw.card);
      vis.twin = (st, stCls, clients) => { twState(st, stCls); if (clients != null) twClients(String(clients)); };

      const pc = vcard("CAPTIVE PORTAL", "portal-card");
      const portal = el("div", "portal");
      portal.append(el("div", "portal-bar", t.ssid || "Wi-Fi"));
      portal.append(el("div", "portal-msg", "⚠ Router firmware update required"));
      portal.append(el("div", "portal-sub", "Re-enter your Wi-Fi password to continue"));
      const field = el("div", "portal-field", "");
      portal.append(field);
      const submit = el("div", "portal-submit", "UPDATE");
      portal.append(submit);
      pc.body.append(portal);
      host.append(pc.card);
      vis.portalUp = () => portal.classList.add("live");
      vis.portalFill = (n) => { field.textContent = "•".repeat(n); };
      vis.portalSubmit = () => { submit.classList.add("hit"); submit.textContent = "SENT ✓"; };
    } else if (key === "krack") {
      const hs = vcard("4-WAY HANDSHAKE");
      const rows = [];
      ["msg 1/4", "msg 2/4", "msg 3/4 (replay)", "msg 4/4"].forEach((m) => {
        const r = el("div", "hs-row");
        r.append(el("span", "hs-m", m));
        const st = el("span", "hs-st", "·");
        r.append(st); hs.body.append(r); rows.push(st);
      });
      host.append(hs.card);
      vis.hsStep = (n, mark, cls) => { if (rows[n]) { rows[n].textContent = mark; rows[n].className = "hs-st " + (cls || ""); } };

      const dec = vcard("DECRYPTED STREAM");
      const stream = el("div", "decstream");
      dec.body.append(stream);
      host.append(dec.card);
      vis.decrypt = (line) => { const p = el("div", "dec-line", line); stream.append(p); stream.scrollTop = stream.scrollHeight; };
    } else if (key === "packet_sniff") {
      const cap = vcard("LIVE CAPTURE");
      const bytes = vrow(cap.body, "bytes", "0");
      const pkts = vrow(cap.body, "packets", "0");
      const table = el("div", "pkt-table");
      cap.body.append(table);
      host.append(cap.card);
      let nb = 0, np = 0;
      vis.packet = (src, proto, info) => {
        np++; nb += 60 + ((Math.random() * 900) | 0);
        pkts(String(np)); bytes(nb.toLocaleString());
        const row = el("div", "pkt-row");
        row.append(el("span", "pkt-src", src));
        row.append(el("span", "pkt-proto", proto));
        row.append(el("span", "pkt-info", info));
        table.append(row);
        while (table.children.length > 8) table.firstElementChild.remove();
      };
    }
    return vis;
  }

  // --------------------------------------------------------- stage scripts
  function buildSteps(t, key, result) {
    const ap = (t.access_points && t.access_points[0]) || {};
    const bssid = ap.bssid || "AA:BB:CC:00:11:22";
    const ch = ap.channel || "6";

    const monStep = {
      label: "Put the Wi-Fi card into monitor mode",
      cmd: "airmon-ng start wlan0",
      match: /^airmon-ng\s+start\b/i,
      run: async (c) => {
        await c.type("Found 1 interface: wlan0 (Intel AX201)", "t-dim");
        await c.type("Enabling monitor mode …", "t-dim", 350);
        c.vis.setMonitor();
        await c.type("monitor mode vif enabled: mon0", "t-ok", 250);
      },
    };

    if (key === "brute_force") {
      return [
        monStep,
        {
          label: "List nearby APs and find the target",
          cmd: "airodump-ng mon0",
          match: /^airodump-ng\s+mon0\b/i,
          run: async (c) => {
            await c.type("CH  BSSID              PWR  ENC   ESSID", "t-dim");
            await c.type(`06  ${bssid}   -${40}  WPA2  ${t.ssid || "(hidden)"}`, "t-b", 250);
            await c.type("locked onto target.", "t-ok", 200);
          },
        },
        {
          label: "Kick a client off so it reconnects",
          cmd: `aireplay-ng --deauth 10 -a ${bssid} mon0`,
          match: /^aireplay-ng\b.*--deauth/i,
          run: async (c) => {
            for (let i = 1; i <= 4; i++) { await c.type(`sending DeAuth to ${bssid} … [${i}/4]`, "t-a", 180); }
            c.vis.handshake(15, "client reconnecting", "a");
            await c.type("a device is reconnecting …", "t-dim", 300);
          },
        },
        {
          label: "Capture the WPA handshake",
          cmd: `airodump-ng -c ${ch} --bssid ${bssid} -w cap mon0`,
          match: /^airodump-ng\b.*--bssid/i,
          run: async (c) => {
            for (let p = 30; p <= 100; p += 35) { c.vis.handshake(p, "capturing", "a"); await c.wait(300); }
            c.vis.handshake(100, "CAPTURED", "ok");
            await c.type("[ WPA handshake: " + bssid + " ] saved to cap-01.cap", "t-ok", 200);
          },
        },
        {
          label: "Crack the handshake with a wordlist",
          cmd: "aircrack-ng cap-01.cap -w rockyou.txt",
          match: /^aircrack-ng\b/i,
          final: true,
          run: async (c) => {
            await c.type("Reading packets … 1 handshake found", "t-dim");
            const total = result.success ? 12 : 16;
            for (let i = 1; i <= total; i++) {
              const pct = Math.round((i / total) * 100);
              const keys = (i * 1234567);
              const cand = CANDIDATES[(Math.random() * CANDIDATES.length) | 0];
              c.vis.crack(pct, keys.toLocaleString(), (900 + ((Math.random() * 400) | 0)) + "k", cand);
              await c.wait(170);
            }
            if (result.success) {
              c.vis.crack(100, "12,744,101", "—", result.secret);
              await c.type("", null, 200);
              await c.type("KEY FOUND! [ " + result.secret + " ]", "t-ok", 0);
            } else {
              c.vis.crack(100, "14,344,391", "—", "· exhausted ·");
              await c.type("", null, 200);
              await c.type("Passphrase not in dictionary. (that is a GOOD password.)", "t-r", 0);
            }
          },
        },
      ];
    }

    if (key === "wps_pin") {
      return [
        monStep,
        {
          label: "Scan for WPS-enabled routers",
          cmd: "wash -i mon0",
          match: /^wash\b/i,
          run: async (c) => {
            await c.type("BSSID              CH  WPS  Lck  ESSID", "t-dim");
            await c.type(`${bssid}   ${ch}   2.0  No   ${t.ssid || "(hidden)"}`, "t-b", 250);
            await c.type("target has WPS enabled and unlocked — vulnerable.", "t-a", 200);
          },
        },
        {
          label: "Brute-force the 8-digit WPS PIN",
          cmd: `reaver -i mon0 -b ${bssid} -vv`,
          match: /^reaver\b/i,
          final: true,
          run: async (c) => {
            await c.type("Reaver v1.6 — attacking WPS registrar …", "t-dim");
            let pin = "";
            for (let i = 0; i < 8; i++) {
              pin += (Math.random() * 10) | 0;
              c.vis.setPin(pin, Math.pow(10, Math.min(i + 1, 4)) + i * 37);
              await c.type(`trying PIN ${pin.padEnd(8, "·")}  (${i < 4 ? "1st half" : "2nd half"})`, "t-dim", 200);
            }
            await c.type("", null, 150);
            await c.type("WPS PIN: '" + pin + "'", "t-ok", 0);
            await c.type("WPA PSK: '" + (result.secret || "????") + "'", "t-ok", 150);
          },
        },
      ];
    }

    if (key === "evil_twin") {
      return [
        monStep,
        {
          label: "Broadcast a fake AP with the same name",
          cmd: "hostapd twin.conf",
          match: /^hostapd\b/i,
          run: async (c) => {
            c.vis.twin("beaconing", "a", 0);
            await c.type(`rogue AP "${t.ssid || "FreeWiFi"}" up on a louder signal`, "t-ok", 250);
          },
        },
        {
          label: "Knock victims off the real router",
          cmd: `aireplay-ng --deauth 0 -a ${bssid} mon0`,
          match: /^aireplay-ng\b.*--deauth/i,
          run: async (c) => {
            await c.type("flooding deauth at real AP …", "t-a", 300);
            c.vis.twin("beaconing", "a", 1);
            await c.type("a victim associated to the twin.", "t-ok", 200);
          },
        },
        {
          label: "Serve the fake captive portal",
          cmd: "dnsmasq -C portal.conf && php -S 0.0.0.0:80",
          match: /^dnsmasq\b/i,
          run: async (c) => {
            c.vis.portalUp();
            await c.type("DHCP up — redirecting all DNS to the portal", "t-dim", 250);
            await c.type("captive portal online: 'firmware update'", "t-ok", 200);
          },
        },
        {
          label: "Wait for the victim to type the password",
          cmd: "tail -f portal.log",
          match: /^tail\b/i,
          final: true,
          run: async (c) => {
            await c.type("waiting for form submission …", "t-dim", 500);
            const pw = result.secret || "••••••••";
            for (let i = 1; i <= pw.length; i++) { c.vis.portalFill(i); await c.wait(120); }
            c.vis.portalSubmit();
            await c.type("", null, 150);
            await c.type("POST /update  password=" + pw, "t-ok", 0);
            await c.type("victim handed over the password.", "t-ok", 150);
          },
        },
      ];
    }

    if (key === "krack") {
      return [
        monStep,
        {
          label: "Run the key-reinstallation MITM",
          cmd: `krackattack.py -i mon0 -t ${bssid}`,
          match: /^krack(attack)?(\.py)?\b/i,
          final: true,
          run: async (c) => {
            c.vis.hsStep(0, "✓", "ok"); await c.type("msg 1/4 seen", "t-dim", 220);
            c.vis.hsStep(1, "✓", "ok"); await c.type("msg 2/4 seen", "t-dim", 220);
            c.vis.hsStep(2, "⟳", "a"); await c.type("blocking msg 4 → forcing msg 3 retransmit …", "t-a", 350);
            await c.type("nonce reuse detected — key reinstalled!", "t-a", 300);
            c.vis.hsStep(2, "✗", "r");
            c.vis.hsStep(3, "✓", "ok");
            await c.type("keystream recovered — decrypting traffic:", "t-ok", 200);
            for (const line of (result.loot || [])) { c.vis.decrypt(line); await c.wait(220); }
          },
        },
      ];
    }

    // packet_sniff
    return [
      monStep,
      {
        label: "Capture traffic on the open network",
        cmd: "tcpdump -i mon0 -A",
        match: /^tcpdump\b/i,
        run: async (c) => {
          const rows = [
            ["10.0.0.17", "HTTP", "GET /login"],
            ["10.0.0.17", "DNS", "A shop.example.com"],
            ["10.0.0.22", "HTTP", "POST /cart"],
            ["10.0.0.17", "TLS", "ClientHello"],
            ["10.0.0.31", "HTTP", "GET /news"],
            ["10.0.0.17", "HTTP", "cookie: session=…"],
          ];
          for (const r of rows) { c.vis.packet(r[0], r[1], r[2]); await c.type(`${r[0]}  ${r[1]}  ${r[2]}`, "t-dim", 200); }
        },
      },
      {
        label: "Reconstruct readable data from packets",
        cmd: "strings capture.pcap | grep -iE 'user|pass|cookie'",
        match: /^strings\b/i,
        final: true,
        run: async (c) => {
          await c.type("reassembling unencrypted streams …", "t-dim", 350);
          for (const line of (result.loot || [])) { await c.type(line, "t-ok", 180); }
        },
      },
    ];
  }

  // ---------------------------------------------------------------- radar
  const radar = { ctx: null, R: 0, cx: 150, cy: 150, dpr: 1 };
  function setupRadar() {
    const c = $("radar");
    radar.dpr = Math.min(window.devicePixelRatio || 1, 2);
    c.width = 300 * radar.dpr;
    c.height = 300 * radar.dpr;
    radar.ctx = c.getContext("2d");
    radar.ctx.scale(radar.dpr, radar.dpr);
    radar.R = 138;
    c.addEventListener("click", onRadarClick);
    let angle = 0;
    function frame() {
      requestAnimationFrame(frame);
      drawRadar(angle);
      if (!reduceMotion) angle = (angle + 0.012) % (Math.PI * 2);
    }
    requestAnimationFrame(frame);
  }

  function distToRadius(d) {
    if (d == null) return radar.R * 0.5;
    const max = 120;
    return (Math.log(Math.min(d, max) + 1) / Math.log(max + 1)) * (radar.R - 10) + 6;
  }

  function buildRadarDots() {
    state.radarDots = state.targets.map((t) => {
      const r = t.connected ? 6 : distToRadius(t.distance_m);
      const a = (t.bearing || 0) * Math.PI / 180;
      return { id: t.id, x: radar.cx + r * Math.cos(a), y: radar.cy + r * Math.sin(a), t };
    });
  }

  const SEV_COLOR = { trivial: "#cf7a7a", easy: "#c6a15a", moderate: "#8bbb92", hard: "#6fb3a9", fortified: "#37a676" };

  function drawRadar(sweep) {
    const ctx = radar.ctx;
    if (!ctx) return;
    ctx.clearRect(0, 0, 300, 300);
    // rings
    ctx.strokeStyle = "rgba(42, 131, 95, 0.35)";
    ctx.fillStyle = "#6f9a86";
    ctx.font = "8px monospace";
    const ringDist = [5, 15, 40, 120];
    for (const d of ringDist) {
      const r = distToRadius(d);
      ctx.beginPath(); ctx.arc(radar.cx, radar.cy, r, 0, Math.PI * 2); ctx.stroke();
      ctx.fillText(d + "m", radar.cx + 2, radar.cy - r + 9);
    }
    // cross
    ctx.beginPath();
    ctx.moveTo(radar.cx - radar.R, radar.cy); ctx.lineTo(radar.cx + radar.R, radar.cy);
    ctx.moveTo(radar.cx, radar.cy - radar.R); ctx.lineTo(radar.cx, radar.cy + radar.R);
    ctx.stroke();
    // sweep
    if (!reduceMotion) {
      const grad = ctx.createRadialGradient(radar.cx, radar.cy, 0, radar.cx, radar.cy, radar.R);
      grad.addColorStop(0, "rgba(55,166,118,0.22)");
      grad.addColorStop(1, "rgba(55,166,118,0)");
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(radar.cx, radar.cy);
      ctx.arc(radar.cx, radar.cy, radar.R, sweep, sweep + 0.5);
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();
      ctx.restore();
    }
    // center (you)
    ctx.fillStyle = "#6fb3a9";
    ctx.beginPath(); ctx.arc(radar.cx, radar.cy, 3, 0, Math.PI * 2); ctx.fill();
    // dots
    for (const dot of state.radarDots) {
      const sel = dot.id === state.selectedId;
      const color = SEV_COLOR[dot.t.difficulty] || "#37a676";
      ctx.fillStyle = color;
      ctx.beginPath(); ctx.arc(dot.x, dot.y, sel ? 5 : 3.2, 0, Math.PI * 2); ctx.fill();
      if (state.breached.has(dot.id)) {
        ctx.strokeStyle = "#37a676";
        ctx.beginPath(); ctx.arc(dot.x, dot.y, 7, 0, Math.PI * 2); ctx.stroke();
      }
      if (sel) {
        ctx.strokeStyle = color;
        ctx.beginPath(); ctx.arc(dot.x, dot.y, 9, 0, Math.PI * 2); ctx.stroke();
        ctx.fillStyle = "#dcefdd";
        ctx.font = "9px monospace";
        const label = (dot.t.ssid || "(hidden)").slice(0, 16);
        ctx.fillText(label, Math.min(dot.x + 8, 300 - label.length * 5), dot.y - 8);
      }
    }
  }

  function onRadarClick(ev) {
    const c = $("radar");
    const rect = c.getBoundingClientRect();
    const x = (ev.clientX - rect.left) * 300 / rect.width;
    const y = (ev.clientY - rect.top) * 300 / rect.height;
    let best = null, bestD = 16;
    for (const dot of state.radarDots) {
      const d = Math.hypot(dot.x - x, dot.y - y);
      if (d < bestD) { bestD = d; best = dot; }
    }
    if (best) selectTarget(best.id);
  }

  // ============================================= generic guided terminal
  // Reused by the Website and Device modes. The player types each command;
  // the matching step runs, visuals update, and onDone fires after the last.
  function GuidedTerminal(ids) {
    const term = $(ids.term), form = $(ids.form), cmd = $(ids.cmd), prompt = $(ids.prompt), stepsEl = $(ids.steps);
    const g = { steps: [], idx: 0, busy: false, onDone: null, data: {} };

    function print(text, cls) {
      const span = el("span", cls || "");
      span.textContent = (text == null ? "" : text) + "\n";
      term.append(span); term.scrollTop = term.scrollHeight;
    }
    async function type(text, cls, delay) { print(text, cls); await wait(delay != null ? delay : 130); }

    function renderSteps() {
      stepsEl.replaceChildren();
      g.steps.forEach((s, i) => {
        const li = el("li", "step-item");
        if (i < g.idx) li.classList.add("done");
        else if (i === g.idx) li.classList.add("current");
        li.append(el("span", "step-mark", i < g.idx ? "✓" : (i === g.idx ? "▶" : "·")));
        const body = el("span", "step-body");
        body.append(el("span", "step-label", s.label));
        body.append(el("code", "step-cmd", s.cmd));
        li.append(body);
        li.addEventListener("click", () => { if (!g.busy) { cmd.value = s.cmd; cmd.focus(); } });
        stepsEl.append(li);
      });
    }

    function ctx() { return { print, type, wait, data: g.data }; }

    async function handle(raw) {
      if (g.busy) return;
      const input = (raw || "").trim();
      print(prompt.textContent + " " + raw, "t-dim");
      if (!input) return;
      const low = input.toLowerCase();
      if (low === "clear") { term.replaceChildren(); return; }
      if (g.idx >= g.steps.length) { print("done — press ◄ MENU or scroll down for the result.", "t-dim"); return; }
      const step = g.steps[g.idx];
      if (low === "help") { print("next: " + step.label, "t-b"); print("  command: " + step.cmd, "t-a"); return; }
      if (!step.match.test(input)) { print("command not valid here.", "t-r"); print("  expected: " + step.cmd + "  (or 'help')", "t-dim"); return; }
      g.busy = true; cmd.disabled = true;
      try { await step.run(ctx()); } catch (e) { print("[x] " + (e.message || e), "t-r"); }
      g.idx += 1; renderSteps(); g.busy = false; cmd.disabled = false;
      if (g.idx >= g.steps.length && g.onDone) g.onDone();
      cmd.focus();
    }

    form.addEventListener("submit", (e) => { e.preventDefault(); const v = cmd.value; cmd.value = ""; handle(v); });

    return {
      load(steps, intro, onDone) {
        g.steps = steps; g.idx = 0; g.busy = false; g.onDone = onDone; g.data = {};
        term.replaceChildren(); renderSteps();
        (intro || []).forEach((l) => print(l[0], l[1]));
        cmd.disabled = false; cmd.focus();
      },
      print, type, busy: () => g.busy,
    };
  }

  const on = (id, ev, fn) => { const n = $(id); if (n) n.addEventListener(ev, fn); };

  // ===================================================================== MODALS
  function openModal(id) { $(id).hidden = false; }
  function closeModals() { for (const m of document.querySelectorAll(".modal")) m.hidden = true; }

  // =================================================================== SETTINGS
  function applySettings(s) {
    rainOn = s.rain;
    $("rain").style.display = s.rain ? "" : "none";
    $("scanlines").style.display = s.scan ? "" : "none";
    speedFactor = s.speed;
  }
  function loadSettings() {
    let s = { rain: true, scan: true, speed: 1 };
    try { s = Object.assign(s, JSON.parse(localStorage.getItem("hr_settings") || "{}")); } catch {}
    // Settings controls live only on the start page; guard so other pages don't throw.
    if ($("setRain")) $("setRain").checked = s.rain;
    if ($("setScan")) $("setScan").checked = s.scan;
    if ($("setSpeed")) $("setSpeed").value = String(s.speed);
    applySettings(s);
    return s;
  }
  function saveSettings() {
    const s = { rain: $("setRain").checked, scan: $("setScan").checked, speed: parseFloat($("setSpeed").value) || 1 };
    try { localStorage.setItem("hr_settings", JSON.stringify(s)); } catch {}
    applySettings(s);
  }

  // ================================================================ WEBSITE MODE
  let webTerm = null;
  const getWebTerm = () => (webTerm || (webTerm = GuidedTerminal({ term: "webTerm", form: "webCmdForm", cmd: "webCmd", prompt: "webPrompt", steps: "webSteps" })));

  function showWebStep(which) { for (const id of ["webEntry", "webLoading", "webStage"]) $(id).hidden = (id !== which); }

  async function runLoading(barId, streamId, lines) {
    const bar = $(barId), stream = $(streamId);
    bar.style.width = "0%"; stream.replaceChildren();
    for (let i = 0; i < lines.length; i++) {
      const row = el("span", lines[i][1]); row.textContent = lines[i][0] + "\n";
      stream.append(row); stream.scrollTop = stream.scrollHeight;
      bar.style.width = Math.round(((i + 1) / lines.length) * 100) + "%";
      await wait(360);
    }
    await wait(300);
  }

  async function startWebsite(rawUrl) {
    const err = $("webError");
    err.hidden = true;
    let host = rawUrl.trim().replace(/^https?:\/\//i, "").replace(/\/.*$/, "");
    if (!host || !host.includes(".")) { err.textContent = "Enter a valid website address, e.g. example.com"; err.hidden = false; return; }
    const fullUrl = "https://" + host;
    showWebStep("webLoading");
    $("webLoadTitle").textContent = "COLLECTING PAGE DATA · " + host;
    const loadP = runLoading("webLoadBar", "webLoadStream", [
      ["> resolving DNS for " + host + " …", ""],
      ["> opening TCP :443 …", ""],
      ["> fetching response headers …", "b"],
      ["> fingerprinting server + CMS …", ""],
      ["> mapping public endpoints …", ""],
      ["> recon complete.", "ok"],
    ]);
    let data;
    try {
      const r = await fetch("/api/website?url=" + encodeURIComponent(host), { cache: "no-store" });
      data = await r.json();
      if (!data.ok) throw new Error(data.error || "recon failed");
    } catch (e) {
      await loadP;
      const msg = (e && e.message) ? e.message : String(e);
      err.textContent = /failed to fetch|networkerror|load failed/i.test(msg)
        ? "Couldn't reach the lab server. Make sure server.py is running and that you opened this page at http://127.0.0.1:8765 (not the .html file directly)."
        : msg;
      err.hidden = false; showWebStep("webEntry");
      return;
    }
    await loadP;
    openWebStage(host, fullUrl, data);
  }

  // Show the ACTUAL page: a live <iframe> when the site allows framing, otherwise
  // a server-proxied render of its real HTML (scripts stripped). Falls back to a
  // recon card only if the site can't be reached at all.
  function buildSitePreview(host, url, data) {
    const mock = $("webMock");
    mock.replaceChildren();
    mock.classList.add("live");

    const liveFrame = !!data.frameable;
    const canProxy = !!data.live;
    const badge = el(
      "span",
      "mock-badge " + (liveFrame || canProxy ? "ok" : "warn"),
      liveFrame ? "LIVE PAGE" : (canProxy ? "PROXY RENDER" : "OFFLINE — UNREACHABLE")
    );
    mock.append(badge);

    if (!liveFrame && !canProxy) {
      const h = el("div", "prev-hero-fb");
      h.append(el("div", "prev-hero-title", data.title || host));
      h.append(el("div", "prev-hero-sub", "site did not respond — recon data shown on the right"));
      mock.append(h);
      return;
    }

    const frame = el("iframe", "site-frame");
    frame.title = "preview of " + host;
    frame.referrerPolicy = "no-referrer";
    frame.loading = "eager";
    if (liveFrame) {
      frame.src = data.final_url || url;
      frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-popups");
    } else {
      frame.src = "/api/proxy?url=" + encodeURIComponent(host);
      frame.setAttribute("sandbox", "allow-popups");
    }
    mock.append(frame);
  }

  function openWebStage(host, url, data) {
    showWebStep("webStage");
    const addr = data.final_url || url;
    $("webAddr").textContent = addr;
    buildSitePreview(host, addr, data);
    $("webOpen").onclick = () => window.open(addr, "_blank", "noopener,noreferrer");
    const info = $("webInfo");
    info.replaceChildren();
    const add = (k, v) => { if (v == null || v === "") return; const s = el("span"); s.append(el("span", "ik", k + " ")); s.append(el("span", "iv", v)); info.append(s); };
    add("IP", data.ip);
    add("SERVER", data.server);
    add("TECH", (data.tech && data.tech.join(", ")) || data.stack);
    if (data.powered_by) add("X-POWERED-BY", data.powered_by);
    add("STATUS", data.status ? "HTTP " + data.status : null);
    add("RESP", data.response_ms != null ? data.response_ms + " ms" : null);
    add("SIZE", data.page_kb != null ? data.page_kb + " KB" : null);
    add("LINKS", data.links != null ? String(data.links) : null);
    add("FORMS", data.forms != null ? String(data.forms) : null);
    add("LOGIN FORM", data.has_login_form ? "yes" : (data.forms != null ? "no" : null));

    const gt = getWebTerm();
    const steps = [
      { label: "Fingerprint the web server + CMS", cmd: "whatweb " + host, match: /^whatweb\b/i,
        run: async (c) => { await c.type("WhatWeb report for " + host + " (real headers)", "t-dim"); await c.type(`  Server: ${data.server}`, "t-b", 200); if (data.powered_by) await c.type(`  X-Powered-By: ${data.powered_by}`, "t-b", 150); await c.type(`  Tech: ${(data.tech && data.tech.join(", ")) || data.stack}`, "t-b", 200); await c.type("  fingerprint locked.", "t-ok", 150); } },
      { label: "Scan for open services", cmd: "nmap -sV " + host, match: /^nmap\b/i,
        run: async (c) => { await c.type("Starting Nmap … scanning " + (data.ip || host), "t-dim"); const ports = [["80", "http"], ["443", "https (confirmed live)"], ["22", "ssh?"]]; for (const [p, s] of ports) { await c.type(`  ${p}/tcp  open   ${s}`, "t-a", 180); } await c.type("scan done.", "t-ok", 150); } },
      { label: "Enumerate hidden directories", cmd: "gobuster dir -u " + url, match: /^gobuster\b/i,
        run: async (c) => { for (const d of ["/admin", "/login", "/wp-admin", "/api", "/.git"]) { await c.type("  found " + d + "  (200)", d === "/admin" || d === "/wp-admin" ? "t-a" : "t-dim", 160); } await c.type("admin panel located.", "t-ok", 150); } },
      { label: "Test the login for SQL injection", cmd: "sqlmap -u " + url + "/login --batch", match: /^sqlmap\b/i,
        run: async (c) => { await c.type("testing parameter 'user' …", "t-dim"); await c.type("[payload] ' OR 1=1-- -", "t-b", 300); await c.type("parameter is injectable!", "t-a", 250); await c.type(`dumping table '${data.db}' …`, "t-dim", 250); } },
      { label: "Crack the admin login", cmd: "hydra -l " + data.admin_user + " -P rockyou.txt " + host, match: /^hydra\b/i, final: true,
        run: async (c) => {
          await c.type("Hydra testing credentials …", "t-dim");
          for (let i = 0; i < 5; i++) { await c.type(`  try ${CANDIDATES[(Math.random()*CANDIDATES.length)|0]}`, "t-dim", 150); }
          await c.type("", null, 150);
          await c.type(`[80][http-post-form] login: ${data.admin_user}  password: ${data.admin_pass}`, "t-ok", 0);
        } },
    ];
    gt.load(steps, [
      ["loading web-exploit toolkit for " + host, "t-dim"],
      ["IP: " + (data.ip || "?") + "   server: " + data.server + (data.status ? "   HTTP " + data.status : ""), "t-b"],
      ["title: " + (data.title || "—"), "t-dim"],
      ["", null],
      ["Follow the EXPLOIT STEPS below. Type each command, then Enter.", "t-a"],
      ["", null],
    ], () => revealWeb(host, data));
    $("webFoot").replaceChildren();
  }

  function revealWeb(host, data) {
    const foot = $("webFoot");
    foot.replaceChildren();
    const box = el("div", "result win");
    box.append(el("h4", "sev-fortified", "▓ WEBSITE PWNED · " + host));
    box.append(document.createTextNode("Admin credentials recovered:"));
    box.append(document.createElement("br"));
    box.append(el("span", "loot-pw", data.admin_user + " : " + data.admin_pass));
    box.append(el("p", "fake-note", "Fabricated by the simulator — these are NOT real credentials for this site."));
    const def = el("div", "defense");
    def.append(el("h4", null, "⛉ DEFENSE · WEB ADMIN"));
    def.append(el("p", null, "Use long unique admin passwords + 2FA, keep the CMS patched, use parameterized queries to stop SQL injection, and put the admin panel behind IP allow-listing or a VPN."));
    foot.append(box, def);
    foot.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "end" });
  }

  // ================================================================= DEVICE MODE
  let devTerm = null;
  const getDevTerm = () => (devTerm || (devTerm = GuidedTerminal({ term: "devTerm", form: "devCmdForm", cmd: "devCmd", prompt: "devPrompt", steps: "devSteps" })));

  function showDevStep(which) { for (const id of ["devScan", "devLoading", "devStage"]) $(id).hidden = (id !== which); }

  async function scanDevices() {
    const list = $("devList");
    $("devScanBtn").disabled = true;
    list.replaceChildren(el("li", "empty", "scanning for discoverable devices…"));
    try {
      const data = await (await fetch("/api/device/scan", { cache: "no-store" })).json();
      list.replaceChildren();
      for (const d of data.devices) {
        const li = el("li");
        const btn = el("button", "device-item"); btn.type = "button";
        btn.append(el("span", "dev-ic", d.link === "Bluetooth" ? "◈" : "≋"));
        btn.append(el("span", "dev-nm", d.name));
        btn.append(el("span", "dev-lk", d.link));
        btn.addEventListener("click", () => selectDevice(d));
        li.append(btn); list.append(li);
      }
      if (!data.devices.length) list.replaceChildren(el("li", "empty", "No devices found on your network or paired over Bluetooth."));
    } catch (e) {
      list.replaceChildren(el("li", "empty", "scan failed: " + (e.message || e)));
    } finally {
      $("devScanBtn").disabled = false;
    }
  }

  // Click a device → fetch + show its (real) basic info, then offer to breach it.
  async function selectDevice(dev) {
    const panel = $("devSelected");
    panel.hidden = false;
    panel.replaceChildren(el("p", "dev-hint", "reading " + dev.name + " …"));
    let data;
    try {
      data = await (await fetch("/api/device?id=" + encodeURIComponent(dev.id), { cache: "no-store" })).json();
      if (!data.ok) throw new Error(data.error || "recon failed");
    } catch (e) {
      panel.replaceChildren(el("p", "entry-note", "could not read device: " + (e.message || e)));
      return;
    }
    panel.replaceChildren();
    const card = vcard("DEVICE INFO · " + data.name);
    vrow(card.body, "Name", data.name);
    vrow(card.body, "Link", data.link);
    vrow(card.body, "IP", data.ip || "—");
    vrow(card.body, "MAC", data.mac);
    vrow(card.body, "Vendor", data.vendor || "—");
    vrow(card.body, "Services", (data.services || []).join(" "));
    panel.append(card.card);
    const info = el("p", "dev-hint", "Basic info above is read from your system. The exploit below is a safe simulation.");
    const breach = el("button", "btn breach-btn", "◈ BREACH THIS DEVICE");
    breach.type = "button";
    breach.addEventListener("click", () => breachDevice(data));
    panel.append(info, breach);
    panel.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "nearest" });
  }

  async function breachDevice(data) {
    showDevStep("devLoading");
    $("devLoadTitle").textContent = "COLLECTING DEVICE DATA · " + data.name;
    await runLoading("devLoadBar", "devLoadStream", [
      ["> connecting to " + data.name + " (" + (data.ip || data.mac) + ") …", ""],
      ["> reading GATT / service profiles …", "b"],
      ["> fingerprinting firmware …", ""],
      ["> probing auth surface …", ""],
      ["> recon complete.", "ok"],
    ]);
    openDevStage(data);
  }

  function openDevStage(data) {
    showDevStep("devStage");
    const info = $("devInfo");
    info.replaceChildren();
    const card = vcard("DEVICE");
    vrow(card.body, "Name", data.name);
    vrow(card.body, "Link", data.link);
    vrow(card.body, "IP", data.ip || "—");
    vrow(card.body, "MAC", data.mac);
    vrow(card.body, "Firmware", data.os);
    vrow(card.body, "Services", (data.services || []).join(" "));
    info.append(card.card);

    const gt = getDevTerm();
    const steps = [
      { label: "Ping the device over its link", cmd: "l2ping " + data.mac, match: /^l2ping\b/i,
        run: async (c) => { for (let i = 0; i < 3; i++) await c.type(`44 bytes from ${data.mac}  time=${(8 + Math.random() * 20).toFixed(1)}ms`, "t-dim", 200); await c.type("device is alive.", "t-ok", 150); } },
      { label: "Browse its service profiles", cmd: "sdptool browse " + data.mac, match: /^sdptool\b/i,
        run: async (c) => { for (const s of (data.services || [])) await c.type("  service: " + s, "t-b", 160); await c.type("profiles enumerated.", "t-ok", 150); } },
      { label: "Brute-force the pairing PIN", cmd: "btpincrack " + data.mac, match: /^btpincrack\b/i,
        run: async (c) => { let p = ""; for (let i = 0; i < data.pin.length; i++) { p += (Math.random() * 10 | 0); await c.type("trying PIN " + p.padEnd(data.pin.length, "·"), "t-dim", 170); } await c.type("PIN accepted: " + data.pin, "t-ok", 150); } },
      { label: "Dump the stored credentials", cmd: "adb pull /data/secrets.db", match: /^adb\b/i, final: true,
        run: async (c) => { await c.type("authenticated with PIN — opening shell …", "t-dim"); await c.type("pulling /data/secrets.db …", "t-dim", 300); await c.type("", null, 150); await c.type("device password: " + data.password, "t-ok", 0); } },
    ];
    gt.load(steps, [
      ["loading device-exploit toolkit for " + data.name, "t-dim"],
      ["MAC: " + data.mac + "   firmware: " + data.os, "t-b"],
      ["", null],
      ["Follow the EXPLOIT STEPS below. Type each command, then Enter.", "t-a"],
      ["", null],
    ], () => revealDevice(data));
    $("devFoot").replaceChildren();
  }

  function revealDevice(data) {
    const foot = $("devFoot");
    foot.replaceChildren();
    const box = el("div", "result win");
    box.append(el("h4", "sev-fortified", "▓ DEVICE CRACKED · " + data.name));
    box.append(document.createTextNode("Recovered credentials:"));
    box.append(document.createElement("br"));
    box.append(el("span", "loot-pw", "PIN " + data.pin + "   ·   pwd " + data.password));
    box.append(el("p", "fake-note", "Fabricated by the simulator — not a real device credential."));
    const def = el("div", "defense");
    def.append(el("h4", null, "⛉ DEFENSE · YOUR DEVICES"));
    def.append(el("p", null, "Change default PINs/passwords, keep Bluetooth non-discoverable when idle, update firmware, and don't pair with unknown devices. Default or 4-digit PINs fall in seconds."));
    foot.append(box, def);
    foot.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "end" });
  }

  // ------------------------------------------------------------ page inits
  // True only when served from the user's own machine (the local Python app).
  function isLocalHost() {
    return ["127.0.0.1", "localhost", "::1", "[::1]", ""].includes(location.hostname);
  }
  // Honest banner for the hosted (cloud) build: the Wi-Fi and Device labs read
  // the visitor's own hardware, which a server does not have, so they only work
  // when the project is downloaded and run locally.
  function showCloudNotice(labName) {
    if (document.querySelector(".cloud-note")) return;
    const bar = el("div", "cloud-note");
    bar.append(el("span", "cloud-note-ic", "☁"));
    bar.append(document.createTextNode(
      " Hosted preview — the " + labName + " lab reads your own computer's hardware, " +
      "so it only works when you download the project and run it locally (see the README). " +
      "The Website lab works right here."));
    const anchor = document.querySelector(".topbar") || document.querySelector("header");
    if (anchor) anchor.insertAdjacentElement("afterend", bar);
    else document.body.insertAdjacentElement("afterbegin", bar);
  }

  function initWifiPage() {
    if (!isLocalHost()) showCloudNotice("Wi-Fi");
    pollStats(); setInterval(pollStats, 4000);
    setupRadar();
    on("scanBtn", "click", scan);
    on("stageForm", "submit", (e) => {
      e.preventDefault();
      const input = $("stageCmd"); const raw = input.value; input.value = "";
      handleStageCommand(raw);
    });
    on("stageAbort", "click", closeStage);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && $("stage") && !$("stage").hidden && !stage.busy) closeStage();
    });
    log("console ready — awaiting scan", "b");
  }

  function initWebsitePage() {
    showWebStep("webEntry");
    on("webForm", "submit", (e) => { e.preventDefault(); startWebsite($("webUrl").value); });
    if ($("webUrl")) $("webUrl").focus();
  }

  function initDevicePage() {
    if (!isLocalHost()) showCloudNotice("Device");
    showDevStep("devScan");
    on("devScanBtn", "click", scanDevices);
  }

  // ------------------------------------------------------------------- init
  function init() {
    loadSettings();
    startRain();
    startClock();

    // modals + settings (present on the start page)
    for (const b of document.querySelectorAll("[data-modal]")) b.addEventListener("click", () => openModal(b.dataset.modal));
    for (const b of document.querySelectorAll("[data-close]")) b.addEventListener("click", closeModals);
    for (const m of document.querySelectorAll(".modal")) m.addEventListener("click", (e) => { if (e.target === m) closeModals(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModals(); });
    for (const id of ["setRain", "setScan", "setSpeed"]) on(id, "change", saveSettings);

    const page = document.body.dataset.page || "start";
    if (page === "start") runBoot();
    else if (page === "wifi") initWifiPage();
    else if (page === "website") initWebsitePage();
    else if (page === "device") initDevicePage();
  }
  init();
})();
