/*
 * Purchase-to-pay dashboard. Plain JavaScript + SVG, no libraries.
 * Data comes from data/p2p.js (window.P2P) and data/audit.js (window.AUDIT),
 * both written by the Python scripts in src/.
 */
(function () {
  "use strict";
  const P = window.P2P;
  const A = window.AUDIT;
  const $ = (id) => document.getElementById(id);
  const SVG_NS = "http://www.w3.org/2000/svg";

  // ------------------------------------------------------------------ helpers
  const nf = new Intl.NumberFormat("en-US");
  const fmt = (n) => nf.format(Math.round(n));
  const pct = (x, d = 1) => (x * 100).toFixed(d).replace(/\.0+$/, "") + "%";
  const pctFixed = (x, d = 1) => (x * 100).toFixed(d) + "%";
  function compact(n) {
    const a = Math.abs(n);
    if (a >= 1e9) return (n / 1e9).toFixed(1) + "B";
    if (a >= 1e6) return (n / 1e6).toFixed(1) + "M";
    if (a >= 1e4) return (n / 1e3).toFixed(0) + "K";
    if (a >= 1e3) return (n / 1e3).toFixed(1) + "K";
    return String(Math.round(n));
  }
  const eur = (n) => "€" + compact(n);
  const dur = (h) => (h < 1 ? Math.round(h * 60) + " min" : h < 48 ? h.toFixed(h < 10 ? 1 : 0) + " h" : (h / 24).toFixed(1) + " days");
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

  function el(tag, attrs, parent, text) {
    const e = document.createElementNS(SVG_NS, tag);
    for (const k in attrs || {}) e.setAttribute(k, attrs[k]);
    if (text != null) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  }
  function h(tag, cls, parent, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  }
  function svg(container, w, hgt, label) {
    container.textContent = "";
    return el("svg", { viewBox: `0 0 ${w} ${hgt}`, role: "img", "aria-label": label }, container);
  }
  // Rich text without innerHTML: "**bold**" segments become <b>.
  function rich(parent, text) {
    text.split(/(\*\*[^*]+\*\*)/).forEach((part) => {
      if (part.startsWith("**")) h("b", null, parent, part.slice(2, -2));
      else if (part) parent.appendChild(document.createTextNode(part));
    });
  }

  // ------------------------------------------------------------------ tooltip
  const tip = $("tip");
  function showTip(x, y, title, rows) {
    tip.textContent = "";
    if (title) h("div", "t-title", tip, title);
    rows.forEach((r) => {
      const row = h("div", "t-row", tip);
      const left = h("span", null, row);
      if (r.color) {
        const k = h("i", "t-key", left);
        k.style.borderColor = r.color;
      }
      left.appendChild(document.createTextNode(r.label));
      h("b", null, row, r.value);
    });
    tip.classList.add("show");
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    let left = x + 14, top = y + 14;
    if (left + tw > innerWidth - 8) left = x - tw - 14;
    if (top + th > innerHeight - 8) top = y - th - 14;
    tip.style.left = Math.max(8, left) + "px";
    tip.style.top = Math.max(8, top) + "px";
  }
  const hideTip = () => tip.classList.remove("show");
  function bindTip(node, content, onEnter, onLeave) {
    node.setAttribute("tabindex", "0");
    node.addEventListener("pointermove", (e) => {
      const c = content();
      showTip(e.clientX, e.clientY, c.title, c.rows);
    });
    node.addEventListener("pointerenter", () => onEnter && onEnter());
    node.addEventListener("pointerleave", () => { hideTip(); onLeave && onLeave(); });
    node.addEventListener("focus", () => {
      const r = node.getBoundingClientRect();
      const c = content();
      showTip(r.left + r.width / 2, r.top + r.height / 2, c.title, c.rows);
      onEnter && onEnter();
    });
    node.addEventListener("blur", () => { hideTip(); onLeave && onLeave(); });
  }

  // ------------------------------------------------------------------ vocabulary
  const SHORT = {
    "Create Purchase Order Item": "Order",
    "Create Purchase Requisition Item": "Requisition",
    "Receive Order Confirmation": "Order confirmed",
    "Vendor creates invoice": "Vendor invoices",
    "Record Goods Receipt": "Goods receipt",
    "Record Invoice Receipt": "Invoice booked",
    "Clear Invoice": "Paid",
    "Remove Payment Block": "Unblock payment",
    "Change Quantity": "Change quantity",
    "Change Price": "Change price",
    "Record Service Entry Sheet": "Service entry",
    "Cancel Invoice Receipt": "Cancel invoice",
    "Delete Purchase Order Item": "Delete order",
    "Vendor creates debit memo": "Vendor debit memo",
    "Cancel Goods Receipt": "Cancel goods receipt",
    "Change Approval for Purchase Order": "Change approval",
  };
  const REWORK = new Set(["Change Quantity", "Change Price", "Cancel Invoice Receipt", "Remove Payment Block",
    "Delete Purchase Order Item", "Vendor creates debit memo", "Cancel Goods Receipt", "Change Approval for Purchase Order",
    "Change Delivery Indicator", "Cancel Subsequent Invoice", "Change Currency", "Change Storage Location"]);
  const short = (a) => SHORT[a] || a;
  const CATS = ["All"].concat(P.categories.map((c) => c.category));
  const catLabel = (c) => (c === "All" ? "All" : P.categories.find((x) => x.category === c).label);
  const state = { cat: "All" };

  // ================================================================== PART A
  function renderSummary() {
    const s = P.summary;
    const t = Object.fromEntries(P.tests.map((x) => [x.id, x]));
    const autoIR = P.automation.find((a) => a.activity === "Record Invoice Receipt");
    const invClear = P.cycle_all.find((c) => c.stage.startsWith("Invoice to"));
    $("a-sub").textContent = `${fmt(s.cases)} purchase-order items in ${fmt(s.pos)} purchase orders: ${fmt(s.events)} events, ` +
      `${s.activities} different steps, ${fmt(s.vendors)} vendors, ${s.companies} companies, ${s.users_human} people and ${s.users_batch} batch users. ` +
      `Orders from 2018; events run from ${s.from} to ${s.to}.`;

    const tiles = $("a-tiles");
    tiles.textContent = "";
    const tile = (label, value, note, hero) => {
      const d = h("div", "tile" + (hero ? " hero" : ""), tiles);
      h("span", "label", d, label);
      h("span", "value", d, value);
      if (note) h("span", "note", d, note);
    };
    tile("Order to payment, median", `${Math.round(s.median_e2e)} days`, `10% take longer than ${Math.round(s.p90_e2e)} days`, true);
    tile("Paid items needing a manual unblock", pct(t.payment_block.rate), `${fmt(t.payment_block.cases)} items`);
    tile("Orders raised after the invoice", pct(t.po_after_invoice.rate), `${fmt(t.po_after_invoice.cases)} items · ${eur(t.po_after_invoice.value)}`);
    tile("Same person ordered and received", pct(t.sod_po_gr.rate), `${fmt(t.sod_po_gr.cases)} items`);
    tile("Invoice booking done by people", pct(autoIR.human, 0), `${fmt(autoIR.events)} bookings`);

    // findings
    const after = P.categories.find((c) => c.category === "3-way match, invoice after GR");
    const sodAfter = after.flag_cases.sod_po_gr / after.flag_eligible.sod_po_gr;
    const spend = [...P.spend].sort((a, b) => b.po_after_invoice_rate - a.po_after_invoice_rate);
    const biggest = [...P.spend].sort((a, b) => b.cases - a.cases)[0];
    const happy = P.variants_all.top[0];
    const items = [
      ["info", `Order to payment takes a median of **${Math.round(s.median_e2e)} days**, and 10% of items take more than ${Math.round(s.p90_e2e)} days. The longest wait is between booking the invoice and paying it (median ${Math.round(invClear.median)} days).`],
      ["crit", `**${pct(t.payment_block.rate)} of paid items (${fmt(t.payment_block.cases)})** had a payment block that someone removed by hand. It is the largest source of rework, worth ${eur(t.payment_block.value)} (anonymised).`],
      ["crit", `**${fmt(t.po_after_invoice.cases)} purchase orders were created after the vendor had already invoiced** (${pct(t.po_after_invoice.rate)}, ${eur(t.po_after_invoice.value)}). They are concentrated in ${spend.slice(0, 3).map((x) => `${x.area} (${pct(x.po_after_invoice_rate)})`).join(", ")}, compared with ${pct(biggest.po_after_invoice_rate)} in ${biggest.area}, the largest spend area.`],
      ["warn", `In **${pct(t.sod_po_gr.rate)}** of items the same person created the order and recorded the goods receipt. In the "3-way, invoice after GR" category it is **${pct(sodAfter)}**.`],
      ["warn", `**${fmt(t.cleared_no_gr.cases + t.paid_before_gr.cases)}** 3-way-match items were paid without a goods receipt (${fmt(t.cleared_no_gr.cases)}) or before it (${fmt(t.paid_before_gr.cases)}).`],
      ["ok", `Controls enforced by the system hold: **no** invoice was booked before goods receipt where SAP requires the receipt first (0 of ${fmt(t.ir_before_gr.eligible)}), and **no** user both ordered and booked the invoice for the same item.`],
      ["info", `The process is far from standard: there are **${fmt(P.variants_all.distinct)} distinct paths**. The most common one (${happy.steps.map(short).join(" → ")}) covers only ${pct(happy.share, 0)} of items.`],
      ["info", `**${pct(autoIR.human, 0)} of invoice bookings** are done by named user accounts. Invoice capture (e-invoicing or OCR) is the clearest automation candidate.`],
    ];
    const ul = $("findings");
    ul.textContent = "";
    const icons = { crit: "!", warn: "!", ok: "✓", info: "i" };
    const names = { crit: "Critical", warn: "Warning", ok: "Control works", info: "Insight" };
    items.forEach(([kind, text]) => {
      const li = h("li", null, ul);
      const ico = h("span", "ico " + kind, li, icons[kind]);
      ico.setAttribute("aria-label", names[kind]);
      ico.title = names[kind];
      rich(h("span", null, li), text);
    });
  }

  function renderFilter() {
    const box = $("catFilter");
    box.textContent = "";
    CATS.forEach((c) => {
      const b = h("button", null, box, catLabel(c));
      const n = c === "All" ? P.summary.cases : P.categories.find((x) => x.category === c).cases;
      h("span", "cnt", b, compact(n));
      b.setAttribute("aria-pressed", String(state.cat === c));
      b.addEventListener("click", () => {
        state.cat = c;
        renderFilter();
        renderScoped();
      });
    });
  }

  // ---- process map (arc diagram of the directly-follows graph)
  function renderMap() {
    const m = P.maps[state.cat];
    const nodes = m.nodes;
    const idx = Object.fromEntries(nodes.map((n, i) => [n.id, i]));
    const rowH = 34, top = 16, dotX = 300;
    const W = 680, H = top * 2 + rowH * (nodes.length - 1) + 8;
    const s = svg($("map"), W, H, `Process map for ${catLabel(state.cat)}`);
    const y = (i) => top + i * rowH;
    const maxN = Math.max(...m.edges.map((e) => e.n));
    const c1 = css("--s1"), c2 = css("--s2");

    // guides
    nodes.forEach((n, i) => el("line", { x1: 8, x2: W - 8, y1: y(i), y2: y(i), stroke: css("--grid"), "stroke-width": 1 }, s));

    const edgeG = el("g", {}, s);
    const isRework = (e) => e.from === e.to || REWORK.has(e.to) || e.from === "Clear Invoice" ||
      (e.to === "Create Purchase Order Item" && e.from !== "Create Purchase Requisition Item");
    const edges = [...m.edges].sort((a, b) => b.n - a.n);
    const paths = [];
    edges.forEach((e) => {
      const i = idx[e.from], j = idx[e.to];
      if (i == null || j == null) return;
      let d;
      if (i === j) {
        const yy = y(i);
        d = `M${dotX},${yy - 4} C${dotX + 46},${yy - 22} ${dotX + 46},${yy + 22} ${dotX},${yy + 4}`;
      } else {
        const span = Math.abs(i - j);
        const k = j > i ? 36 + 24 * span : 22 + 15 * span; // downward arcs outside, upward arcs nested inside
        d = `M${dotX},${y(i)} C${dotX + k},${y(i)} ${dotX + k},${y(j)} ${dotX},${y(j)}`;
      }
      const w = 1 + 10 * Math.sqrt(e.n / maxN);
      const color = isRework(e) ? c2 : c1;
      const p = el("path", { d, fill: "none", stroke: color, "stroke-width": w.toFixed(2), "stroke-opacity": 0.55, "stroke-linecap": "round" }, edgeG);
      const hit = el("path", { d, fill: "none", stroke: "transparent", "stroke-width": Math.max(12, w + 6), class: "hit" }, edgeG);
      paths.push({ e, p });
      bindTip(hit, () => ({
        title: `${short(e.from)} → ${short(e.to)}`,
        rows: [
          { label: "Times this happened", value: fmt(e.n), color },
          { label: "Median wait", value: dur(e.median_h) },
          { label: "Type", value: isRework(e) ? "Rework" : "Forward flow" },
        ],
      }), () => highlight((x) => x === e), () => highlight(null));
    });
    function highlight(pred) {
      paths.forEach(({ e, p }) => p.setAttribute("stroke-opacity", pred ? (pred(e) ? 0.95 : 0.08) : 0.55));
    }

    nodes.forEach((n, i) => {
      const g = el("g", { class: "hit" }, s);
      el("rect", { x: 0, y: y(i) - rowH / 2, width: dotX + 8, height: rowH, fill: "transparent" }, g);
      el("text", { x: 228, y: y(i) + 4, "text-anchor": "end", class: "ink" }, g, short(n.id));
      el("text", { x: 280, y: y(i) + 4, "text-anchor": "end" }, g, pct(n.case_share, 0));
      el("circle", { cx: dotX, cy: y(i), r: 5, fill: css("--ink"), stroke: css("--surface"), "stroke-width": 2 }, g);
      bindTip(g, () => ({
        title: n.id,
        rows: [
          { label: "Items with this step", value: `${fmt(n.cases)} (${pct(n.case_share)})` },
          { label: "Events", value: fmt(n.events) },
          { label: "Done by batch users", value: pct(n.batch_share) },
        ],
      }), () => highlight((e) => e.from === n.id || e.to === n.id), () => highlight(null));
    });
    el("text", { x: 280, y: 8, "text-anchor": "end", "font-size": 11 }, s, "of items");
  }

  // ---- variants
  function renderVariants() {
    const v = state.cat === "All" ? P.variants_all : P.categories.find((c) => c.category === state.cat).variants;
    $("var-sub").textContent = `${fmt(v.distinct)} distinct paths; the 10 most common cover ${pct(v.top10_share, 0)} of items. Immediate repeats of the same step are merged.`;
    const box = $("variants");
    box.textContent = "";
    const max = v.top[0].share;
    v.top.slice(0, 7).forEach((x) => {
      const row = h("div", "variant", box);
      h("div", "share", row, pct(x.share));
      const right = h("div", null, row);
      const chips = h("div", "chips", right);
      x.steps.forEach((st, i) => {
        if (i) h("span", "arrow", chips, "→");
        const c = h("span", "chip" + (REWORK.has(st) ? " rework" : ""), chips, short(st));
        c.title = st;
      });
      const bar = h("div", "bar", right);
      bar.style.width = (100 * x.share / max).toFixed(1) + "%";
      h("div", "meta", right, `${fmt(x.cases)} items · median ${x.median_days != null ? x.median_days + " days" : "–"} from first to last step`);
    });
  }

  // ---- compliance tests table
  function renderTests() {
    const tbl = $("tests");
    tbl.textContent = "";
    const head = h("tr", null, h("thead", null, tbl));
    ["Test", "Fail rate", "Items", "Value"].forEach((t, i) => h("th", i ? "r" : null, head, t));
    const body = h("tbody", null, tbl);
    const cat = state.cat === "All" ? null : P.categories.find((c) => c.category === state.cat);
    const rows = P.tests.map((t) => {
      const elig = cat ? cat.flag_eligible[t.id] : t.eligible;
      const n = cat ? cat.flag_cases[t.id] : t.cases;
      const val = cat ? cat.flag_value[t.id] : t.value;
      return { t, elig, n, val, rate: elig ? n / elig : null };
    });
    const maxRate = Math.max(0.01, ...rows.map((r) => r.rate || 0));
    rows.forEach(({ t, elig, n, val, rate }) => {
      const tr = h("tr", null, body);
      const td = h("td", null, tr);
      h("div", "tname", td, t.name);
      h("div", "twhy", td, t.why);
      td.title = t.description;
      const tdr = h("td", "r", tr);
      if (!elig) {
        tdr.textContent = "n/a";
        tdr.title = "No eligible items in this category";
      } else {
        h("div", null, tdr, pctFixed(rate, rate < 0.01 ? 2 : 1));
        if (n === 0) {
          const ok = h("div", "small", tdr, "control holds");
          ok.style.color = "var(--good-text)";
        } else {
          const mb = h("div", "mbar", tdr);
          h("i", null, mb).style.width = (100 * rate / maxRate).toFixed(1) + "%";
        }
      }
      const ti = h("td", "r", tr, elig ? fmt(n) : "–");
      ti.title = elig ? `of ${fmt(elig)} eligible items` : "";
      h("td", "r", tr, elig && n ? eur(val) : "–");
    });
  }

  // ---- cycle times (range bars)
  function renderCycle() {
    const rows = state.cat === "All" ? P.cycle_all : P.categories.find((c) => c.category === state.cat).cycle;
    const W = 560, labelW = 170, rowH = 50, top = 10, axisH = 26;
    const H = top + rowH * rows.length + axisH;
    const s = svg($("cycle"), W, H, "Cycle times in days");
    const maxV = Math.max(30, ...rows.map((r) => r.p90 || 0));
    const tickStep = maxV > 150 ? 60 : 30;
    const xMax = Math.ceil(maxV / tickStep) * tickStep;
    const x = (v) => labelW + (W - labelW - 70) * (v / xMax);
    for (let v = 0; v <= xMax; v += tickStep) {
      el("line", { x1: x(v), x2: x(v), y1: top - 4, y2: H - axisH, stroke: v ? css("--grid") : css("--axis"), "stroke-width": 1 }, s);
      el("text", { x: x(v), y: H - 8, "text-anchor": "middle", class: "num" }, s, v + (v === xMax ? " days" : ""));
    }
    rows.forEach((r, i) => {
      const cy = top + i * rowH + rowH / 2;
      const g = el("g", { class: "hit" }, s);
      el("rect", { x: 0, y: cy - rowH / 2, width: W, height: rowH, fill: "transparent" }, g);
      el("text", { x: 0, y: cy + 4, class: "ink" }, g, r.stage.replace(" (end to end)", ""));
      if (r.median == null) {
        el("text", { x: labelW, y: cy + 4 }, g, "No invoices for this category");
        return;
      }
      el("line", { x1: x(r.p75), x2: x(r.p90), y1: cy, y2: cy, stroke: css("--axis"), "stroke-width": 2 }, g);
      el("line", { x1: x(r.p90), x2: x(r.p90), y1: cy - 5, y2: cy + 5, stroke: css("--axis"), "stroke-width": 2 }, g);
      el("rect", { x: x(r.p25), y: cy - 7, width: Math.max(3, x(r.p75) - x(r.p25)), height: 14, rx: 4, fill: css("--s1") }, g);
      el("line", { x1: x(r.median), x2: x(r.median), y1: cy - 11, y2: cy + 11, stroke: css("--ink"), "stroke-width": 2, "stroke-linecap": "round" }, g);
      el("text", { x: x(r.p90) + 8, y: cy + 4, class: "num" }, g, `${r.median} d`);
      bindTip(g, () => ({
        title: r.stage,
        rows: [
          { label: "Median", value: r.median + " days" },
          { label: "25th – 75th percentile", value: `${r.p25} – ${r.p75} days` },
          { label: "90th percentile", value: r.p90 + " days" },
          { label: "Items measured", value: fmt(r.n) },
        ],
      }));
    });
    const t = $("cycle-table");
    t.textContent = "";
    const hr = h("tr", null, h("thead", null, t));
    ["Stage", "Items", "25th pct", "Median", "75th pct", "90th pct"].forEach((c, i) => h("th", i ? "r" : null, hr, c));
    const b = h("tbody", null, t);
    rows.forEach((r) => {
      const tr = h("tr", null, b);
      h("td", null, tr, r.stage);
      [fmt(r.n), r.p25, r.median, r.p75, r.p90].forEach((v) => h("td", "r", tr, v == null ? "–" : String(v)));
    });
  }

  function renderScoped() {
    const box = $("scoped");
    box.style.opacity = 0.6; // keep the previous frame while re-rendering
    requestAnimationFrame(() => {
      renderMap();
      renderVariants();
      renderTests();
      renderCycle();
      box.style.opacity = 1;
    });
  }

  // ---- spend areas (horizontal bars)
  function renderSpend() {
    const rows = [...P.spend].sort((a, b) => b.po_after_invoice_rate - a.po_after_invoice_rate);
    const W = 560, labelW = 170, rowH = 28, top = 4, axisH = 24;
    const H = top + rowH * rows.length + axisH;
    const s = svg($("spend"), W, H, "After-the-fact purchase orders by spend area");
    const max = Math.ceil(Math.max(...rows.map((r) => r.po_after_invoice_rate)) * 20) / 20;
    const x = (v) => labelW + (W - labelW - 50) * (v / max);
    for (let v = 0; v <= max + 1e-9; v += 0.05) {
      el("line", { x1: x(v), x2: x(v), y1: top, y2: H - axisH, stroke: v ? css("--grid") : css("--axis"), "stroke-width": 1 }, s);
      el("text", { x: x(v), y: H - 6, "text-anchor": "middle", class: "num" }, s, pct(v, 0));
    }
    rows.forEach((r, i) => {
      const cy = top + i * rowH + rowH / 2;
      const g = el("g", { class: "hit" }, s);
      el("rect", { x: 0, y: cy - rowH / 2, width: W, height: rowH, fill: "transparent" }, g);
      el("text", { x: labelW - 10, y: cy + 4, "text-anchor": "end", class: "ink" }, g, r.area);
      const w = Math.max(1, x(r.po_after_invoice_rate) - labelW);
      el("path", { d: roundedBarH(labelW, cy - 8, w, 16, 4), fill: css("--s1") }, g);
      el("text", { x: labelW + w + 6, y: cy + 4, class: "num" }, g, pct(r.po_after_invoice_rate));
      bindTip(g, () => ({
        title: r.area,
        rows: [
          { label: "Orders after invoice", value: pct(r.po_after_invoice_rate), color: css("--s1") },
          { label: "Items", value: fmt(r.cases) },
          { label: "Median order to payment", value: r.median_e2e + " days" },
        ],
      }));
    });
    const t = $("spend-table");
    t.textContent = "";
    const hr = h("tr", null, h("thead", null, t));
    ["Spend area", "Items", "Orders after invoice", "Median order to payment (days)"].forEach((c, i) => h("th", i ? "r" : null, hr, c));
    const b = h("tbody", null, t);
    rows.forEach((r) => {
      const tr = h("tr", null, b);
      h("td", null, tr, r.area);
      [fmt(r.cases), pct(r.po_after_invoice_rate), r.median_e2e].forEach((v) => h("td", "r", tr, String(v)));
    });
  }
  // bar with a square baseline (left) and a 4px rounded data end (right)
  function roundedBarH(x, y, w, hh, r) {
    r = Math.min(r, w, hh / 2);
    return `M${x},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + hh - r} Q${x + w},${y + hh} ${x + w - r},${y + hh} H${x} Z`;
  }
  function roundedBarV(x, yBase, w, hh, r) {
    r = Math.min(r, hh, w / 2);
    const yt = yBase - hh;
    return `M${x},${yBase} V${yt + r} Q${x},${yt} ${x + r},${yt} H${x + w - r} Q${x + w},${yt} ${x + w},${yt + r} V${yBase} Z`;
  }

  // ---- end-to-end histogram (columns)
  function renderHist() {
    const bins = P.e2e_hist.filter((b) => b.n > 0);
    const W = 560, left = 44, top = 18, axisH = 34, plotH = 200;
    const H = top + plotH + axisH;
    const s = svg($("hist"), W, H, "Distribution of order-to-payment days");
    const max = Math.max(...bins.map((b) => b.n));
    const step = max > 40000 ? 20000 : 10000;
    const yMax = Math.ceil(max / step) * step;
    const y = (v) => top + plotH - plotH * (v / yMax);
    for (let v = 0; v <= yMax; v += step) {
      el("line", { x1: left, x2: W, y1: y(v), y2: y(v), stroke: v ? css("--grid") : css("--axis"), "stroke-width": 1 }, s);
      el("text", { x: left - 8, y: y(v) + 4, "text-anchor": "end", class: "num" }, s, compact(v));
    }
    const band = (W - left) / bins.length;
    const bw = Math.min(24, band - 6);
    bins.forEach((b, i) => {
      const cx = left + band * i + band / 2;
      const label = b.to == null ? `${b.from}+` : `${b.from}–${b.to}`;
      const g = el("g", { class: "hit" }, s);
      el("rect", { x: cx - band / 2, y: top, width: band, height: plotH, fill: "transparent" }, g);
      el("path", { d: roundedBarV(cx - bw / 2, y(0), bw, Math.max(1, y(0) - y(b.n)), 4), fill: css("--s1") }, g);
      el("text", { x: cx, y: H - axisH + 16, "text-anchor": "middle", "font-size": 11, class: "num" }, g, label);
      if (b.n === max) el("text", { x: cx, y: y(b.n) - 6, "text-anchor": "middle", class: "ink num" }, g, fmt(b.n));
      bindTip(g, () => ({ title: `${label} days`, rows: [{ label: "Paid items", value: fmt(b.n), color: css("--s1") }] }));
    });
    el("text", { x: W, y: H - 2, "text-anchor": "end" }, s, "days from order to payment");
    const t = $("hist-table");
    t.textContent = "";
    const hr = h("tr", null, h("thead", null, t));
    ["Days", "Paid items"].forEach((c, i) => h("th", i ? "r" : null, hr, c));
    const tb = h("tbody", null, t);
    bins.forEach((b) => {
      const tr = h("tr", null, tb);
      h("td", null, tr, b.to == null ? `${b.from}+` : `${b.from}–${b.to}`);
      h("td", "r", tr, fmt(b.n));
    });
  }

  function renderAutomation() {
    const t = $("auto");
    t.textContent = "";
    const hr = h("tr", null, h("thead", null, t));
    ["Step", "Events", "Done by batch users"].forEach((c, i) => h("th", i ? "r" : null, hr, c));
    const b = h("tbody", null, t);
    P.automation.slice(0, 11).forEach((a) => {
      const tr = h("tr", null, b);
      h("td", null, tr, short(a.activity)).title = a.activity;
      h("td", "r", tr, fmt(a.events));
      const td = h("td", "r", tr);
      if (a.batch === 0 && a.human === 0) {
        h("div", "muted", td, "no user recorded");
      } else {
        h("div", null, td, pct(a.batch));
        const mb = h("div", "mbar", td);
        h("i", null, mb).style.width = Math.max(1, 100 * a.batch) + "%";
      }
    });
  }

  function renderDQ() {
    const q = P.quality;
    const ul = $("dq");
    ul.textContent = "";
    const item = (n, text) => {
      const li = h("li", null, ul);
      h("span", "n", li, n);
      rich(h("span", null, li), text);
    };
    item(fmt(q.cases_bad_timestamp), `cases **removed**: they contain ${q.events_bad_timestamp} events with impossible timestamps (earliest ${q.min_timestamp}, latest ${q.max_timestamp}; the orders are from 2018).`);
    item(fmt(q.same_minute_repeats), `events repeat the same step, user and value within the same minute, mostly ${q.same_minute_repeats_top} lines. **Kept**: timestamps only have minute precision, so these are separate postings.`);
    item(fmt(q.events_no_user), `events have no user: vendor-side steps (vendor invoices, debit memos) and service entry sheets. **Excluded** from the segregation-of-duties and automation analysis.`);
    item(fmt(q.clean_cases), `purchase-order items analysed (${fmt(q.clean_events)} events) after cleaning. Euro values were anonymised by the data publisher, so they show relative size, not real money.`);
  }

  // ================================================================== PART B
  const TEST_SHORT = { duplicate: "Duplicate", split: "Split below limit", off_hours: "Off-hours", round: "Round amount",
    benford: "Benford vendor", bank_match: "Employee bank account", sod: "SoD: vendor creator posts", no_po: "No PO" };

  function renderAuditTiles() {
    const s = A.summary;
    const box = $("b-tiles");
    box.textContent = "";
    const tile = (label, value, note) => {
      const d = h("div", "tile", box);
      h("span", "label", d, label);
      h("span", "value", d, value);
      if (note) h("span", "note", d, note);
    };
    tile("Vendor invoices analysed", fmt(s.invoices), `${s.year} · ${fmt(s.vendors)} vendors · ${s.users} AP and purchasing users`);
    tile("Invoices without a purchase order", pct(s.no_po_share), "Not an error on its own, but raises the risk score");
    tile("Invoices flagged by at least one test", fmt(s.flagged_invoices), `${pct(s.flagged_invoices / s.invoices)} of all invoices`);
    tile("Value of flagged invoices", eur(s.flagged_value), `of ${eur(s.value)} in total`);
  }

  function renderAuditTests() {
    const t = $("b-tests");
    t.textContent = "";
    const hr = h("tr", null, h("thead", null, t));
    ["Test", "SAP tables", "Flagged", "Planted anomalies caught", "Precision", "Value flagged"].forEach((c, i) => h("th", i > 1 ? "r" : null, hr, c));
    const b = h("tbody", null, t);
    A.tests.forEach((x) => {
      const tr = h("tr", null, b);
      const td = h("td", null, tr);
      h("div", "tname", td, x.name);
      h("div", "twhy", td, x.description);
      h("td", "small", tr).appendChild(Object.assign(document.createElement("code"), { textContent: x.tables }));
      h("td", "r", tr, `${fmt(x.flagged)} ${x.unit}`);
      const c = h("td", "r", tr);
      if (x.planted == null) {
        h("span", "muted", c, "supporting indicator");
      } else {
        const ok = x.caught === x.planted;
        const pill = h("span", "pill " + (ok ? "status-ok" : "status-warn"), c);
        h("span", "dot", pill);
        pill.appendChild(document.createTextNode(`${x.caught} of ${x.planted}`));
      }
      const p = h("td", "r", tr);
      if (x.precision == null) p.textContent = "–";
      else {
        h("div", null, p, pct(x.precision, 0));
        const mb = h("div", "mbar", p);
        h("i", null, mb).style.width = 100 * x.precision + "%";
      }
      h("td", "r", tr, x.flagged_value != null ? eur(x.flagged_value) : "–");
    });
  }

  function renderBenford() {
    const bf = A.benford;
    const v = bf.vendors.find((x) => x.flag) || bf.vendors[0];
    $("bf-vendor-name").textContent = `Flagged vendor: ${v.name}`;
    $("bf-sub").textContent = `Share of invoices whose amount starts with each digit. All invoices together follow Benford's law closely (MAD ${bf.overall_mad}). ` +
      `Of ${bf.vendors_tested} vendors with 50+ invoices, one fails: ${v.name} (${v.n} invoices, MAD ${v.mad}, chi-square ${fmt(v.chi2)}). It has far too many amounts starting with 5–9.`;
    const W = 560, left = 40, top = 12, plotH = 200, axisH = 28;
    const H = top + plotH + axisH;
    const s = svg($("benford"), W, H, "Benford first-digit test");
    const max = Math.max(...bf.expected, ...bf.overall, ...v.observed);
    const yMax = Math.ceil(max * 10) / 10;
    const y = (val) => top + plotH - plotH * (val / yMax);
    for (let t = 0; t <= yMax + 1e-9; t += 0.1) {
      el("line", { x1: left, x2: W, y1: y(t), y2: y(t), stroke: t ? css("--grid") : css("--axis"), "stroke-width": 1 }, s);
      el("text", { x: left - 8, y: y(t) + 4, "text-anchor": "end", class: "num" }, s, pct(t, 0));
    }
    const band = (W - left) / 9, bw = 14;
    const cx = (i) => left + band * i + band / 2;
    const c1 = css("--s1"), c2 = css("--s2");
    for (let i = 0; i < 9; i++) {
      const g = el("g", { class: "hit" }, s);
      el("rect", { x: cx(i) - band / 2, y: top, width: band, height: plotH, fill: "transparent" }, g);
      el("path", { d: roundedBarV(cx(i) - bw - 1, y(0), bw, Math.max(1, y(0) - y(bf.overall[i])), 4), fill: c1 }, g);
      el("path", { d: roundedBarV(cx(i) + 1, y(0), bw, Math.max(1, y(0) - y(v.observed[i])), 4), fill: c2 }, g);
      el("text", { x: cx(i), y: H - 8, "text-anchor": "middle", class: "num ink" }, g, String(i + 1));
      bindTip(g, () => ({
        title: `Leading digit ${i + 1}`,
        rows: [
          { label: "Benford expected", value: pctFixed(bf.expected[i]), color: css("--ink") },
          { label: "All invoices", value: pctFixed(bf.overall[i]), color: c1 },
          { label: v.name, value: pctFixed(v.observed[i]), color: c2 },
        ],
      }));
    }
    const pts = bf.expected.map((e, i) => `${cx(i)},${y(e)}`).join(" ");
    el("polyline", { points: pts, fill: "none", stroke: css("--ink"), "stroke-width": 2, "stroke-linejoin": "round", "pointer-events": "none" }, s);
    bf.expected.forEach((e, i) => el("circle", { cx: cx(i), cy: y(e), r: 4, fill: css("--ink"), stroke: css("--surface"), "stroke-width": 2, "pointer-events": "none" }, s));

    const t = $("benford-table");
    t.textContent = "";
    const hr = h("tr", null, h("thead", null, t));
    ["Digit", "Benford expected", "All invoices", v.name].forEach((c, i) => h("th", i ? "r" : null, hr, c));
    const tb = h("tbody", null, t);
    for (let i = 0; i < 9; i++) {
      const tr = h("tr", null, tb);
      h("td", null, tr, String(i + 1));
      [bf.expected[i], bf.overall[i], v.observed[i]].forEach((val) => h("td", "r", tr, pctFixed(val)));
    }
  }

  function renderHeat() {
    const grid = A.heat;
    const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const W = 560, left = 40, top = 6, cell = (W - left) / 24, ch = 22, legendH = 46;
    const H = top + ch * 7 + legendH;
    const s = svg($("heat"), W, H, "Invoice entries by weekday and hour");
    const max = Math.max(...grid.flat());
    const steps = ["--seq-1", "--seq-2", "--seq-3", "--seq-4", "--seq-5", "--seq-6", "--seq-7"].map(css);
    // log scale so a handful of night-time entries is still visible next to thousands at noon
    const level = (n) => (n === 0 ? -1 : Math.min(6, Math.floor((Math.log(n) / Math.log(max + 1)) * 7)));
    grid.forEach((row, d) => {
      el("text", { x: left - 8, y: top + d * ch + ch / 2 + 4, "text-anchor": "end" }, s, days[d]);
      row.forEach((n, hr) => {
        const lv = level(n);
        const r = el("rect", { x: left + hr * cell + 1, y: top + d * ch + 1, width: cell - 2, height: ch - 2, rx: 3,
          fill: lv < 0 ? css("--seq-0") : steps[lv], class: "hit" }, s);
        bindTip(r, () => ({ title: `${days[d]} ${String(hr).padStart(2, "0")}:00–${String(hr).padStart(2, "0")}:59`, rows: [{ label: "Invoices entered", value: fmt(n) }] }));
      });
    });
    [0, 6, 12, 18, 23].forEach((hr) => el("text", { x: left + hr * cell + cell / 2, y: top + ch * 7 + 16, "text-anchor": "middle", class: "num" }, s, `${String(hr).padStart(2, "0")}:00`));
    // legend ramp
    const ly = top + ch * 7 + 28;
    el("text", { x: left, y: ly + 11 }, s, "None");
    el("rect", { x: left + 40, y: ly, width: 16, height: 14, rx: 3, fill: css("--seq-0") }, s);
    el("text", { x: left + 72, y: ly + 11 }, s, "Fewer");
    steps.forEach((c, i) => el("rect", { x: left + 116 + i * 20, y: ly, width: 18, height: 14, rx: 3, fill: c }, s));
    el("text", { x: left + 116 + 7 * 20 + 6, y: ly + 11 }, s, `More (max ${fmt(max)} per hour slot, log scale)`);
  }

  function renderTop() {
    const t = $("top");
    t.textContent = "";
    const hr = h("tr", null, h("thead", null, t));
    ["Document (BELNR)", "Vendor", "Amount", "Entered", "User", "Reference", "Score", "Why flagged"].forEach((c, i) => h("th", i === 2 || i === 6 ? "r" : null, hr, c));
    const b = h("tbody", null, t);
    A.top.slice(0, 15).forEach((r) => {
      const tr = h("tr", null, b);
      h("td", "num", tr, r.belnr);
      const v = h("td", null, tr, r.vendor);
      v.title = "LIFNR " + r.lifnr;
      h("td", "r", tr, "€" + r.amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
      h("td", "num", tr, `${r.date} ${r.time.slice(0, 5)}`);
      h("td", null, tr, r.user);
      h("td", null, tr, r.ref);
      h("td", "r", tr, String(r.score));
      const td = h("td", null, tr);
      const box = h("div", "tests-chips", td);
      r.tests.forEach((x) => h("span", "chip", box, TEST_SHORT[x] || x));
    });
  }

  // ------------------------------------------------------------------ boot
  function renderAll() {
    renderSummary();
    renderFilter();
    renderMap();
    renderVariants();
    renderTests();
    renderCycle();
    renderSpend();
    renderHist();
    renderAutomation();
    renderDQ();
    renderAuditTiles();
    renderAuditTests();
    renderBenford();
    renderHeat();
    renderTop();
  }
  renderAll();
  // charts read colours from CSS variables, so redraw when the OS switches light/dark
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", renderAll);
  addEventListener("scroll", hideTip, { passive: true });
})();
