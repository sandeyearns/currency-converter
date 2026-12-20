// The web page logic. No libraries needed: plain JavaScript.
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const els = {
    form: $("convert-form"), amount: $("amount"), base: $("base"), target: $("target"),
    swap: $("swap"), convertBtn: $("convert-btn"), result: $("result"),
    askForm: $("ask-form"), question: $("question"), askBtn: $("ask-btn"), askResult: $("ask-result"),
    canvas: $("chart"), ranges: $("ranges"), histTitle: $("history-title"),
    stats: $("history-stats"), hover: $("hover-info"), histMsg: $("history-msg"),
  };

  let currentDays = 30;     // chart range
  let currentPoints = [];   // [{date, rate}, ...] for the chart
  let latestRequest = "";   // so an old, slow reply cannot overwrite a newer one
  let layout = null;        // chart geometry, used by the hover code

  // ---------- small helpers ----------
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;   // textContent = safe, never runs HTML
    return node;
  }

  function fmt(value, maxDigits) {
    return Number(value).toLocaleString(undefined, { maximumFractionDigits: maxDigits });
  }

  async function api(path, options) {
    const response = await fetch(path, options);
    let body = null;
    try { body = await response.json(); } catch (e) { /* reply was not JSON */ }
    if (!response.ok) {
      let message = "Something went wrong (" + response.status + ").";
      if (body && typeof body.detail === "string") {
        message = body.detail;
      } else if (body && Array.isArray(body.detail) && body.detail.length) {
        message = body.detail[0].msg || message;       // validation errors from FastAPI
      }
      throw new Error(message);
    }
    return body;
  }

  function showError(box, message) {
    box.className = "result error";
    box.replaceChildren(el("div", "", message));
  }

  function setBusy(button, busy, busyText) {
    if (busy) { button.dataset.label = button.textContent; button.textContent = busyText; }
    else if (button.dataset.label) { button.textContent = button.dataset.label; }
    button.disabled = busy;
  }

  // ---------- 1. convert ----------
  function renderResult(d) {
    let note = "";
    if (d.cached === true) note = " \u00b7 from cache";
    else if (d.cached === false) note = " \u00b7 fresh from Frankfurter";
    els.result.className = "result ok";
    els.result.replaceChildren(
      el("div", "big", fmt(d.amount, 2) + " " + d.base + " = " + fmt(d.result, 2) + " " + d.target),
      el("div", "small", "1 " + d.base + " = " + fmt(d.rate, 4) + " " + d.target +
        " \u00b7 rate date " + d.rate_date + note)
    );
  }

  async function runConvert() {
    const amount = els.amount.value;
    const base = els.base.value.trim().toUpperCase();
    const target = els.target.value.trim().toUpperCase();
    els.base.value = base;
    els.target.value = target;

    if (!(parseFloat(amount) > 0)) {
      showError(els.result, "Please enter an amount greater than 0.");
      return;
    }
    setBusy(els.convertBtn, true, "Converting...");
    try {
      const data = await api("/api/convert?amount=" + encodeURIComponent(amount) +
        "&base=" + encodeURIComponent(base) + "&target=" + encodeURIComponent(target));
      renderResult(data);
      loadHistory();
    } catch (e) {
      showError(els.result, e.message);
    } finally {
      setBusy(els.convertBtn, false);
    }
  }

  els.form.addEventListener("submit", (ev) => { ev.preventDefault(); runConvert(); });

  els.swap.addEventListener("click", () => {
    const keep = els.base.value;
    els.base.value = els.target.value;
    els.target.value = keep;
    runConvert();
  });

  // ---------- 2. ask in plain English ----------
  els.askForm.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const question = els.question.value.trim();
    if (question.length < 3) { showError(els.askResult, "Please type a question."); return; }
    setBusy(els.askBtn, true, "Thinking...");
    try {
      const data = await api("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question }),
      });
      els.askResult.className = "result ok";
      els.askResult.replaceChildren(el("pre", "answer", data.answer));
      if (data.data) {                       // also fill the Convert box and the chart
        els.amount.value = data.data.amount;
        els.base.value = data.data.base;
        els.target.value = data.data.target;
        renderResult(data.data);
        loadHistory();
      }
    } catch (e) {
      showError(els.askResult, e.message);
    } finally {
      setBusy(els.askBtn, false);
    }
  });

  // ---------- 3. history chart ----------
  function renderStats(h) {
    const sign = h.change_percent >= 0 ? "+" : "";
    const items = [
      ["Latest", fmt(h.last, 4)],
      ["Lowest", fmt(h.min, 4)],
      ["Highest", fmt(h.max, 4)],
      ["Change", sign + h.change_percent + "%"],
    ];
    els.stats.replaceChildren(...items.map(([label, value]) => {
      const box = el("div", "stat");
      box.append(el("span", "label", label), el("strong", "", value));
      return box;
    }));
  }

  function decimalsFor(range) {
    if (range < 0.01) return 5;
    if (range < 0.1) return 4;
    if (range < 1) return 3;
    if (range < 10) return 2;
    return 1;
  }

  function drawChart(hoverIndex) {
    const canvas = els.canvas;
    const ratio = window.devicePixelRatio || 1;
    const width = canvas.clientWidth || 700;
    const height = 260;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const pts = currentPoints;
    if (pts.length < 2) { layout = null; return; }

    const css = getComputedStyle(document.documentElement);
    const lineColor = css.getPropertyValue("--line").trim() || "#1f5fbf";
    const gridColor = css.getPropertyValue("--grid").trim() || "#e3e7ec";
    const textColor = css.getPropertyValue("--muted").trim() || "#5d6877";

    const pad = { left: 62, right: 14, top: 12, bottom: 28 };
    const w = width - pad.left - pad.right;
    const h = height - pad.top - pad.bottom;

    const values = pts.map((p) => p.rate);
    let min = Math.min(...values);
    let max = Math.max(...values);
    if (min === max) { min -= 1; max += 1; }
    else { const margin = (max - min) * 0.08; min -= margin; max += margin; }

    const x = (i) => pad.left + (i / (pts.length - 1)) * w;
    const y = (v) => pad.top + (1 - (v - min) / (max - min)) * h;
    layout = { pad: pad, w: w, count: pts.length };

    // grid lines + y labels
    const digits = decimalsFor(max - min);
    ctx.font = "12px system-ui, sans-serif";
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const v = min + ((max - min) * i) / 4;
      const yy = Math.round(y(v)) + 0.5;
      ctx.strokeStyle = gridColor;
      ctx.beginPath(); ctx.moveTo(pad.left, yy); ctx.lineTo(width - pad.right, yy); ctx.stroke();
      ctx.fillStyle = textColor;
      ctx.fillText(v.toFixed(digits), pad.left - 8, yy);
    }

    // x labels: first and last date
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    ctx.fillStyle = textColor;
    ctx.fillText(pts[0].date, pad.left, height - pad.bottom + 8);
    ctx.textAlign = "right";
    ctx.fillText(pts[pts.length - 1].date, width - pad.right, height - pad.bottom + 8);

    // the line
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 2;
    ctx.lineJoin = "round";
    ctx.beginPath();
    pts.forEach((p, i) => { if (i === 0) ctx.moveTo(x(i), y(p.rate)); else ctx.lineTo(x(i), y(p.rate)); });
    ctx.stroke();

    // marker: the hovered day, or the latest day
    const marker = hoverIndex >= 0 ? hoverIndex : pts.length - 1;
    if (hoverIndex >= 0) {
      ctx.strokeStyle = gridColor;
      ctx.beginPath(); ctx.moveTo(x(marker), pad.top); ctx.lineTo(x(marker), pad.top + h); ctx.stroke();
    }
    ctx.fillStyle = lineColor;
    ctx.beginPath(); ctx.arc(x(marker), y(pts[marker].rate), 4, 0, Math.PI * 2); ctx.fill();
  }

  async function loadHistory() {
    const base = els.base.value.trim().toUpperCase();
    const target = els.target.value.trim().toUpperCase();
    const key = base + "-" + target + "-" + currentDays;
    latestRequest = key;
    els.histTitle.textContent = base + " to " + target;
    els.histMsg.textContent = "Loading chart...";
    try {
      const h = await api("/api/history?base=" + encodeURIComponent(base) +
        "&target=" + encodeURIComponent(target) + "&days=" + currentDays);
      if (key !== latestRequest) return;       // a newer request has started
      currentPoints = h.points;
      els.histMsg.textContent = "";
      els.hover.textContent = "Move over the chart to see a day's rate.";
      drawChart(-1);
      renderStats(h);
    } catch (e) {
      if (key !== latestRequest) return;
      currentPoints = [];
      drawChart(-1);
      els.stats.replaceChildren();
      els.histMsg.textContent = "Could not load the chart: " + e.message;
    }
  }

  els.ranges.addEventListener("click", (ev) => {
    const button = ev.target.closest("button[data-days]");
    if (!button) return;
    currentDays = parseInt(button.dataset.days, 10);
    els.ranges.querySelectorAll("button").forEach((b) => {
      const on = b === button;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    loadHistory();
  });

  els.canvas.addEventListener("pointermove", (ev) => {
    if (!layout || currentPoints.length < 2) return;
    const rect = els.canvas.getBoundingClientRect();
    const position = (ev.clientX - rect.left - layout.pad.left) / layout.w;
    const index = Math.min(layout.count - 1, Math.max(0, Math.round(position * (layout.count - 1))));
    drawChart(index);
    const p = currentPoints[index];
    els.hover.textContent = p.date + ":  1 " + els.base.value.toUpperCase() + " = " +
      fmt(p.rate, 4) + " " + els.target.value.toUpperCase();
  });
  els.canvas.addEventListener("pointerleave", () => {
    if (!layout) return;
    drawChart(-1);
    els.hover.textContent = "Move over the chart to see a day's rate.";
  });

  let resizeTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => drawChart(-1), 150);
  });

  // ---------- start ----------
  runConvert();     // shows the first result and loads the chart
})();
