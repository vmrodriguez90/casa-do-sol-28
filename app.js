/* Casa do Sol: visor de planos, desagües, electricidad, fases, proyectos y presupuestos.
   Sin dependencias ni build. Todos los datos salen de data/*.json y planos/*.svg. */
(() => {
  "use strict";

  const NS = "http://www.w3.org/2000/svg";
  /** Opcional, lo define la página antes de app.js: { soloLectura, capas }. Lo usa la vista publicada como artifact. */
  const INICIO = window.CDS_INICIO || {};
  const $ = (s, r = document) => r.querySelector(s);
  const S = {
    casa: null, fases: null, desagues: null, proyectos: null, config: null, elec: null,
    svgs: {},            // nivel -> {muros, rellenos, detalle} (nodos importados)
    nivel: "pb",
    capas: { etiquetas: true, muebles: true, desagues: true, agua: false, electrica: false, proyectos: true, cotas: true, exterior: true, pdf: false },
    sel: null,           // {tipo:'amb'|'art'|'vent'|'tramo'|'cam'|'rev'|'elec', id}
    resaltar: null,      // id de ambiente pedido por URL
    fase: "actual",
    rev: { on: false, notas: [], marcando: false, borrador: null },
    // editor eléctrico: herramienta = tipo de punto a poner; modo = {tipo:'vincular'|'circuito'|'mover', ...}
    ed: { api: false, estado: "", herramienta: null, modo: null, panel: null, borrador: false, deshacer: [], cola: Promise.resolve(), soloLectura: !!INICIO.soloLectura },
    view: { x: 0, y: 0, w: 0, h: 0 },
  };

  // ---------- utilidades ----------
  const store = {
    get(k, d) { try { const v = localStorage.getItem("cds:" + k); return v ? JSON.parse(v) : d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem("cds:" + k, JSON.stringify(v)); } catch { /* sin storage */ } },
    del(k) { try { localStorage.removeItem("cds:" + k); } catch { /* sin storage */ } },
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function el(tag, attrs = {}, parent, text) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    if (parent) parent.appendChild(n);
    return n;
  }
  const pts = (arr) => arr.map((p) => p.join(",")).join(" ");
  function bbox(poly) {
    const xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]);
    const x0 = Math.min(...xs), y0 = Math.min(...ys), x1 = Math.max(...xs), y1 = Math.max(...ys);
    return { x0, y0, x1, y1, w: x1 - x0, h: y1 - y0, cx: (x0 + x1) / 2, cy: (y0 + y1) / 2 };
  }
  const fmtM = (n) => n == null ? "–" : n.toLocaleString("es-AR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const fmtMoney = (n, cur) => (cur === "USD" ? "US$ " : "$ ") + Math.round(n).toLocaleString("es-AR");
  const tc = () => (S.config?.tipo_cambio?.ars_por_usd) || 1;
  const toARS = (m, cur) => cur === "USD" ? m * tc() : m;
  const toUSD = (m, cur) => cur === "USD" ? m : m / tc();
  const ambiente = (id) => S.casa.ambientes.find((a) => a.id === id);
  const nivelNombre = (id) => S.casa.niveles.find((n) => n.id === id)?.nombre || id;

  function mostrarError(msg) {
    const e = $("#error");
    e.innerHTML = msg;
    e.hidden = false;
  }

  // ---------- carga ----------
  async function cargarJSON(path) {
    let r;
    try { r = await fetch(path, { cache: "no-cache" }); }
    catch { throw new Error(`No se pudo leer <code>${path}</code>. Si abriste el archivo con doble click, levantá un servidor local (ver README).`); }
    if (!r.ok) throw new Error(`No se encontró <code>${path}</code> (${r.status}).`);
    const txt = await r.text();
    try { return JSON.parse(txt); }
    catch (err) { throw new Error(`<code>${path}</code> tiene un error de formato JSON: ${esc(err.message)}`); }
  }
  async function cargarSVG(path) {
    const r = await fetch(path, { cache: "no-cache" });
    if (!r.ok) throw new Error(`No se encontró <code>${path}</code>.`);
    const doc = new DOMParser().parseFromString(await r.text(), "image/svg+xml");
    if (doc.querySelector("parsererror")) throw new Error(`<code>${path}</code> no es un SVG válido.`);
    const g = (id) => doc.getElementById(id);
    return { muros: g("muros"), rellenos: g("artefactos-plano"), detalle: g("detalle") };
  }

  async function init() {
    try {
      const [casa, fases, desagues, proyectos, config] = await Promise.all(
        ["casa", "fases", "desagues", "proyectos", "config"].map((n) => cargarJSON(`data/${n}.json`)));
      Object.assign(S, { casa, fases, desagues, proyectos, config });
      for (const n of casa.niveles) if (n.svg) S.svgs[n.id] = await cargarSVG(n.svg);
      S.cotas = await cargarJSON("planos/cotas.json").catch(() => ({}));
    } catch (err) {
      mostrarError(err.message);
      return;
    }
    await cargarRevision();
    await cargarElectrica();
    if (S.rev.on) { CAPAS.push(["revision", "Marcas de revisión"]); S.capas.revision = true; }
    S.capas = Object.assign(S.capas, INICIO.capas || {}, store.get("capas", {}));
    S.nivel = store.get("nivel", "pb");
    if (!S.casa.niveles.some((n) => n.id === S.nivel)) S.nivel = "pb";
    armarControles();
    armarZoom();
    armarTema();
    armarRevision();
    armarElectrica();
    window.addEventListener("hashchange", ruta);
    ruta();
    if (S.ed.nube) conectarNube();
  }

  // ---------- ruteo ----------
  function ruta() {
    const h = location.hash.replace(/^#/, "") || "plano";
    const [vista, query] = h.split("?");
    const [view, sub] = vista.split("/");
    const params = new URLSearchParams(query || "");
    const views = ["plano", "fases", "proyectos", "presupuesto"];
    const v = views.includes(view) ? view : "plano";
    for (const n of views) $(`#view-${n}`).hidden = n !== v;
    document.querySelectorAll(".tabs a").forEach((a) => {
      if (a.dataset.view === v) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    if (v === "plano") {
      if (sub && S.casa.niveles.some((n) => n.id === sub)) S.nivel = sub;
      const amb = params.get("amb");
      if (amb && ambiente(amb)) { S.nivel = ambiente(amb).nivel; S.sel = { tipo: "amb", id: amb }; }
      const capa = params.get("capa");
      if (capa && capa in S.capas) {
        S.capas[capa] = true;
        store.set("capas", S.capas);
        const cb = $(`[data-capa="${capa}"]`);
        if (cb) cb.checked = true;
      }
      renderNiveles();
      renderPlano(true);
      renderDetalle();
      renderElecUI();
    } else if (v === "fases") renderFases(sub);
    else if (v === "proyectos") renderProyectos();
    else renderPresupuesto();
  }

  // ---------- modo día / noche ----------
  function armarTema() {
    const box = document.querySelector(".tema");
    const pintar = () => {
      const actual = store.get("tema", "auto");
      box.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tema === actual)));
    };
    box.addEventListener("click", (e) => {
      const t = e.target.closest("button")?.dataset.tema;
      if (!t) return;
      store.set("tema", t);
      if (t === "auto") document.documentElement.removeAttribute("data-theme");
      else document.documentElement.setAttribute("data-theme", t);
      pintar();
    });
    pintar();
  }

  // ---------- controles del plano ----------
  const CAPAS = [
    ["etiquetas", "Nombres y medidas"],
    ["muebles", "Muebles sueltos"],
    ["desagues", "Desagües y ventilaciones"],
    ["agua", "Agua (fría y caliente)"],
    ["electrica", "Electricidad (luces, enchufes, teclas)"],
    ["proyectos", "Proyectos activos"],
    ["cotas", "Cotas generales"],
    ["exterior", "Patio, frente y vereda"],
    ["pdf", "Dibujo original del PDF"],
  ];
  function armarControles() {
    const capas = $("#capas");
    capas.innerHTML = CAPAS.map(([k, t]) =>
      `<label><input type="checkbox" data-capa="${k}" ${S.capas[k] ? "checked" : ""}> ${t}</label>`).join("");
    capas.addEventListener("change", (e) => {
      const k = e.target.dataset.capa;
      if (!k) return;
      S.capas[k] = e.target.checked;
      store.set("capas", S.capas);
      if (k === "electrica" && !S.capas.electrica) {
        Object.assign(S.ed, { herramienta: null, modo: null, panel: null });
        if (S.sel?.tipo === "elec") S.sel = null;
      }
      renderPlano(false);
      renderLeyenda();
      renderDetalle();
      renderElecUI();
    });
  }
  function renderNiveles() {
    const box = $("#niveles"), flot = $("#niveles-flot");
    box.innerHTML = S.casa.niveles.map((n) =>
      `<button type="button" role="tab" data-nivel="${n.id}" aria-selected="${n.id === S.nivel}">${esc(n.nombre)}</button>`).join("");
    // selector compacto sobre el plano, para el celular (el panel lateral queda abajo)
    flot.innerHTML = S.casa.niveles.map((n) =>
      `<button type="button" data-nivel="${n.id}" aria-pressed="${n.id === S.nivel}" title="${esc(n.nombre)}">${esc(n.corto)}</button>`).join("");
    box.onclick = flot.onclick = (e) => {
      const b = e.target.closest("button[data-nivel]");
      if (!b) return;
      S.nivel = b.dataset.nivel;
      store.set("nivel", S.nivel);
      if (S.sel?.tipo === "amb" && ambiente(S.sel.id)?.nivel !== S.nivel) S.sel = null;
      if (S.sel?.tipo === "elec" && ePunto(S.sel.id)?.nivel !== S.nivel && S.ed.modo?.tipo !== "vincular") S.sel = null;
      history.replaceState(null, "", `#plano/${S.nivel}`);
      renderNiveles();
      renderPlano(false);
      renderDetalle();
      renderElecUI();
    };
    renderLeyenda();
  }

  function renderLeyenda() {
    const L = $("#leyenda");
    const sw = (cls, shape = "circle") => shape === "circle"
      ? `<svg width="18" height="18" viewBox="0 0 18 18"><circle cx="9" cy="9" r="7" style="fill:var(${cls})"/></svg>`
      : shape === "rect" ? `<svg width="18" height="18" viewBox="0 0 18 18"><rect x="2" y="2" width="14" height="14" rx="2" style="fill:var(${cls})"/></svg>`
      : `<svg width="22" height="18" viewBox="0 0 22 18"><line x1="2" y1="9" x2="20" y2="9" style="stroke:var(${cls});stroke-width:4;stroke-dasharray:${shape === "dash" ? "5 3" : "none"}"/></svg>`;
    let h = `<h2 class="label">Referencias</h2>`;
    if (S.capas.agua) {
      h += `<div class="leyenda-item">${sw("--water", "line")} Agua fría</div>
            <div class="leyenda-item">${sw("--hot", "line")} Agua caliente</div>
            <div class="leyenda-item"><span><b>M</b> medidor · <b>AF</b> subida · <b>BT</b> bajada de tanque · <b>TR</b> tanque</span></div>`;
    }
    if (S.capas.desagues) {
      h += `<div class="leyenda-item">${sw("--drain-1")} Artefacto a cloaca primaria</div>
            <div class="leyenda-item">${sw("--drain-2")} Artefacto a desagüe secundario</div>
            <div class="leyenda-item">${sw("--drain-0")} Sin desagüe</div>
            <div class="leyenda-item">${sw("--vent", "rect")} Ventilación / chimenea</div>
            <div class="leyenda-item">${sw("--drain-1", "line")} Cloaca primaria (Ø 100)</div>
            <div class="leyenda-item">${sw("--drain-2", "line")} Desagüe secundario</div>
            <div class="leyenda-item">${sw("--rain", "line")} Pluvial</div>
            <div class="leyenda-item"><svg width="18" height="18" viewBox="0 0 18 18"><rect x="2" y="2" width="14" height="14" rx="7" style="fill:var(--surface);stroke:var(--drain-1);stroke-width:2"/></svg> Pileta de patio (PPA / PPC) · <b style="font-weight:600">CI</b> cámara</div>
            <div class="leyenda-item">${sw("--warn", "dash")} Estimado, a verificar</div>`;
      const d = S.desagues;
      if ((d.pasos || []).length) {
        h += `<div class="aviso"><strong>Plano sanitario 1998: carga por pasos</strong>
          <ul class="pasos">${d.pasos.map((x) => `<li class="${x.estado}">${x.estado === "aplicado" ? "✓" : "○"} ${x.n}. ${esc(x.titulo)}</li>`).join("")}</ul></div>`;
      }
      if ((d.notas_plano || []).length) {
        h += `<details class="notas-plano"><summary>Notas del plano sanitario</summary><ul>${d.notas_plano.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>`;
      }
      if ((d.pendiente_relevar || []).length) {
        h += `<details class="notas-plano"><summary>Falta verificar en obra (${d.pendiente_relevar.length})</summary><ul>${d.pendiente_relevar.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>`;
      }
    }
    if (S.capas.electrica && S.elec) {
      const ico = (t) => `<span class="ley-ico">${ICONOS[t]}</span>`;
      h += `<div class="leyenda-item">${ico("luz")} Luz · ${ico("enchufe")} Enchufe · ${ico("tecla")} Tecla</div>
            <div class="leyenda-item"><svg width="22" height="18" viewBox="0 0 22 18"><path d="M2,14 Q11,0 20,14" style="fill:none;stroke:var(--ink-2);stroke-width:2;stroke-dasharray:4 3"/></svg> Tecla → lo que prende</div>
            <div class="leyenda-item"><span>Relleno blanco: circuito sin identificar. <b>×2</b>: enchufe doble. Tecla más larga, con dos patitas al costado: tiene un enchufe en la misma placa.</span></div>`;
      for (const c of S.elec.circuitos) {
        const n = S.elec.puntos.filter((p) => p.circuito === c.id).length;
        h += `<div class="leyenda-item"><svg width="18" height="18" viewBox="0 0 18 18"><circle cx="9" cy="9" r="7" style="fill:${c.color};stroke:var(--ink);stroke-width:1.5"/></svg> <span><b>${esc(c.id)}</b>${c.nombre ? " · " + esc(c.nombre) : ""} <span class="muted">(${n})</span></span></div>`;
      }
    }
    h += `<div class="leyenda-item">${sw("--room-wet", "rect")} Local húmedo</div>`;
    if (S.capas.proyectos) h += `<div class="leyenda-item">${sw("--accent", "dash")} Afectado por un proyecto</div>`;
    L.innerHTML = h;
  }

  // ---------- dibujo ----------
  function importar(nodo, cls, parent) {
    if (!nodo) return;
    const g = el("g", { class: cls }, parent);
    for (const c of nodo.children) g.appendChild(document.importNode(c, true));
  }

  function dibujarExterior(g, nivel, opts = {}) {
    const c = S.casa;
    const grupo = el("g", { class: nivel === "pb" ? "" : "faded" }, g);
    for (const z of c.zonas.filter((z) => z.nivel === "pb")) {
      el("polygon", { points: pts(z.poligono), class: `zona-${z.tipo}` }, grupo);
    }
    for (const e of c.elementos_exteriores) {
      if (e.tipo === "arbol") el("circle", { cx: e.centro[0], cy: e.centro[1], r: e.radio, class: "ext-arbol" }, grupo);
      else el("polyline", { points: pts(e.linea), class: { cerco: "ext-cerco", reja: "ext-reja", porton: "ext-porton", "linea-municipal": "ext-lm" }[e.tipo] }, grupo);
    }
    if (nivel === "pb" && !opts.mini) {
      el("text", { x: 707, y: 360, class: "etq-ext" }, grupo, "Patio · césped");
      el("text", { x: 490, y: 760, class: "etq-ext" }, grupo, "Galería");
      el("text", { x: 330, y: 1700, class: "etq-ext" }, grupo, "Acceso vehicular");
      el("text", { x: 1060, y: 1856, class: "etq-ext", "text-anchor": "end", style: "text-anchor:end;font-size:16px" }, grupo, "Línea municipal");
      el("text", { x: 200, y: 2000, class: "etq-ext" }, grupo, "Vereda");
      el("text", { x: 550, y: 2260, class: "etq-ext" }, grupo, "Calle 28");
    }
  }

  function dibujarTechos(g) {
    const c = S.casa;
    for (const t of c.techos) {
      const b = bbox(t.poligono);
      el("polygon", { points: pts(t.poligono), class: "techo" }, g);
      // líneas de chapa en el sentido de la pendiente
      const vertical = t.escurre === "norte-sur";
      const paso = 22;
      if (vertical) for (let x = b.x0 + paso; x < b.x1; x += paso) el("line", { x1: x, y1: b.y0, x2: x, y2: b.y1, class: "techo-chapa" }, g);
      else for (let y = b.y0 + paso; y < b.y1; y += paso) el("line", { x1: b.x0, y1: y, x2: b.x1, y2: y, class: "techo-chapa" }, g);
      if (t.cumbrera) el("polyline", { points: pts(t.cumbrera), class: "cumbrera" }, g);
      const flechas = {
        este: [[b.cx, b.cy, 0]],
        "norte-sur": [[b.cx, (b.y0 + t.cumbrera?.[0][1]) / 2, -90], [b.cx, (b.y1 + t.cumbrera?.[0][1]) / 2, 90]],
        "este-oeste": [[(b.x0 + t.cumbrera?.[0][0]) / 2, b.cy, 180], [(b.x1 + t.cumbrera?.[0][0]) / 2, b.cy, 0]],
      }[t.escurre] || [];
      for (const [x, y, ang] of flechas) {
        el("path", { d: "M-40,-14 L10,-14 L10,-32 L44,0 L10,32 L10,14 L-40,14 Z", class: "flecha", transform: `translate(${x},${y}) rotate(${ang})` }, g);
      }
      el("text", { x: b.cx, y: b.y0 + 60, class: "etq" , style: "font-size:22px" }, g, t.nombre.replace(/ \(.*\)/, ""));
      el("text", { x: b.cx, y: b.y0 + 88, class: "etq-meta" }, g, `Pendiente ${t.pendiente}`);
    }
    for (const k of c.claraboyas) el("rect", { x: k.rect[0], y: k.rect[1], width: k.rect[2], height: k.rect[3], class: "claraboya" }, g);
    for (const k of c.chimeneas) el("rect", { x: k.rect[0], y: k.rect[1], width: k.rect[2], height: k.rect[3], class: "chimenea" }, g);
  }

  function dibujarAmbientes(g, nivel, interactivo) {
    for (const a of S.casa.ambientes.filter((a) => a.nivel === nivel)) {
      const nh = a.id.includes("-nh-");
      const cls = ["amb", a.humedo ? "humedo" : "", nh ? "nh" : "", S.sel?.tipo === "amb" && S.sel.id === a.id ? "sel" : ""].join(" ");
      const p = el("polygon", { points: pts(a.poligono), class: cls, "data-amb": a.id }, g);
      if (interactivo) el("title", {}, p, a.nombre);
    }
  }

  function dibujarEtiquetas(g, nivel) {
    for (const a of S.casa.ambientes.filter((a) => a.nivel === nivel)) {
      const b = bbox(a.poligono);
      const cx = a.etiqueta?.[0] ?? b.cx, cy = a.etiqueta?.[1] ?? b.cy;
      if (a.id.includes("-nh-")) { el("text", { x: cx, y: cy, class: "etq-chica" }, g, "Área no habitable"); continue; }
      if (a.id.startsWith("placard") || a.numero == null) continue;
      const minimo = b.h < 180 || b.w < 200;
      const nombre = a.nombre.replace(/ \(.*\)/, "").replace("Cocina / comedor diario", "Cocina").toUpperCase();
      const fs = minimo ? 15 : 20;
      const grupo = el("g", { class: "tag" }, g);
      const t = el("text", { x: cx + (fs * 0.7), y: cy, class: "etq", style: `font-size:${fs}px` }, grupo, nombre);
      let anchoTxt = nombre.length * fs * 0.62;
      try { anchoTxt = t.getComputedTextLength() || anchoTxt; } catch { /* sin layout */ }
      const rx = cx + fs * 0.7 - anchoTxt / 2 - fs * 0.95;
      el("circle", { cx: rx, cy: cy - fs * 0.35, r: fs * 0.62, class: "tag-num" }, grupo);
      el("text", { x: rx, y: cy - fs * 0.35, class: "tag-num-t", style: `font-size:${fs * 0.7}px` }, grupo, a.numero);
      if (!minimo && a.area_m2) el("text", { x: cx, y: cy + 22, class: "etq-meta" }, grupo, `${fmtM(a.area_m2)} m²`);
      if (a.cota_piso) {
        const ny = cy + (minimo ? 18 : 46), txt = `NPT ${a.cota_piso}`;
        const w2 = txt.length * 7.6 + 10;
        el("rect", { x: cx - w2 / 2, y: ny - 11, width: w2, height: 18, class: "npt" }, grupo);
        el("text", { x: cx, y: ny + 2, class: "npt-t" }, grupo, txt);
      }
    }
  }


  const CLAVE_COTAS = { pb: "planta-baja", ent: "entrepiso", pa: "planta-alta" };
  function dibujarCotas(g, nivel) {
    const lista = (S.cotas || {})[CLAVE_COTAS[nivel]] || [];
    for (const c of lista) {
      const [[x1, y1], [x2, y2]] = [c.p1, c.p2];
      const horiz = Math.abs(y1 - y2) < 1;
      const grupo = el("g", { class: "cota" }, g);
      el("line", { x1, y1, x2, y2 }, grupo);
      for (const [x, y] of [[x1, y1], [x2, y2]]) {
        el("line", { x1: x - 7, y1: y + 7, x2: x + 7, y2: y - 7 }, grupo);
        el("line", horiz ? { x1: x, y1: y - 10, x2: x, y2: y + 10 } : { x1: x - 10, y1: y, x2: x + 10, y2: y }, grupo);
      }
      const tx = (x1 + x2) / 2, ty = (y1 + y2) / 2, off = 7 * (c.lado || -1);
      const largo = horiz ? Math.abs(x2 - x1) : Math.abs(y2 - y1);
      const fs = largo < 40 ? 11 : largo < 90 ? 14 : 17;
      if (horiz) el("text", { x: tx, y: ty + off + (c.lado > 0 ? fs * 0.8 : 0), style: `font-size:${fs}px` }, grupo, c.texto);
      else el("text", { x: tx + off, y: ty, style: `font-size:${fs}px`, transform: `rotate(-90 ${tx + off} ${ty})`, "dominant-baseline": c.lado > 0 ? "hanging" : "auto" }, grupo, c.texto);
    }
  }


  const ICONO = { lavarropas: "Lr", inodoro: "I", bidet: "Bd", lavatorio: "L", pileta: "P", banera: "B", termotanque: "TT", anafe: "A", parrilla: "Pa", ducha: "D", rejilla: "R" };
  const RED_AGUA = ["agua", "agua-caliente"], TIPO_AGUA = ["medidor", "subida-agua", "bajada-agua", "tanque"];
  const esAgua = (o) => RED_AGUA.includes(o.red) || TIPO_AGUA.includes(o.tipo);
  function dibujarDesagues(g, nivel, capas = S.capas) {
    const d = S.desagues;
    const ver = (o) => o.nivel === nivel && (esAgua(o) ? capas.agua : capas.desagues);
    for (const t of d.tramos.filter(ver)) {
      const sel = S.sel?.tipo === "tramo" && S.sel.id === t.id;
      el("polyline", { points: pts(t.puntos), class: `tramo ${t.red} ${t.estado} ${t.tipo || ""}${sel ? " sel" : ""}` }, g);
      const hit = el("polyline", { points: pts(t.puntos), class: "tramo-hit", "data-tramo": t.id }, g);
      el("title", {}, hit, t.nombre);
      // flecha de sentido de escurrimiento en el último segmento
      const [a, b] = t.puntos.slice(-2);
      const ang = Math.atan2(b[1] - a[1], b[0] - a[0]) * 180 / Math.PI;
      el("path", { d: "M-14,-11 L10,0 L-14,11 Z", class: `tramo-flecha ${t.red}`, transform: `translate(${(a[0] + b[0]) / 2},${(a[1] + b[1]) / 2}) rotate(${ang})` }, g);
    }
    for (const c of d.camaras.filter(ver)) {
      const bajada = (c.tipo || "").startsWith("bajada");
      const chica = bajada || (c.tipo || "").startsWith("pileta") || ["subida-agua", "medidor"].includes(c.tipo);
      const r = bajada ? 15 : chica ? 17 : 22;
      const sel = S.sel?.tipo === "cam" && S.sel.id === c.id;
      const n = el("g", { class: `camara ${c.estado}${chica ? " pp" : ""}${bajada ? " bajada" : ""} ${c.tipo || ""}${sel ? " sel" : ""}`, "data-cam": c.id }, g);
      el("rect", { x: c.pos[0] - r, y: c.pos[1] - r, width: 2 * r, height: 2 * r, rx: chica ? r : 4 }, n);
      el("text", { x: c.pos[0], y: c.pos[1], style: chica ? "font-size:11px" : null }, n, c.sigla || "CI");
      el("title", {}, n, c.nombre);
    }
    for (const v of d.ventilaciones.filter((v) => v.nivel === nivel && capas.desagues)) {
      const n = el("g", { class: "vent", "data-vent": v.id, style: "cursor:pointer" }, g);
      el("rect", { x: v.pos[0] - 13, y: v.pos[1] - 10, width: 26, height: 20, rx: 3 }, n);
      el("text", { x: v.pos[0], y: v.pos[1] }, n, v.id.startsWith("ch") ? "CH" : v.id.startsWith("cv") ? "CV" : "V");
      el("title", {}, n, v.nombre);
    }
    for (const a of d.artefactos.filter((a) => a.nivel === nivel && (capas.desagues || capas.agua))) {
      const tipo = a.desague === "primario" ? "primario" : a.desague === "secundario" ? "secundario" : "sin";
      const n = el("g", { class: `art ${tipo} ${a.estado}`, "data-art": a.id }, g);
      el("circle", { cx: a.pos[0], cy: a.pos[1], r: 17 }, n);
      el("text", { x: a.pos[0], y: a.pos[1] }, n, ICONO[a.tipo] || "•");
      el("title", {}, n, a.nombre);
    }
  }

  function proyectosActivos() {
    return S.proyectos.proyectos.filter((p) => !["terminado", "descartado"].includes(p.estado));
  }
  function dibujarProyectos(g, nivel) {
    for (const p of proyectosActivos()) {
      for (const id of p.ambientes || []) {
        const a = ambiente(id);
        if (a && a.nivel === nivel) el("polygon", { points: pts(a.poligono), class: "proy-amb" }, g);
      }
      for (const o of (p.overlay || []).filter((o) => o.nivel === nivel)) {
        const cls = `proy-ov ov-${o.estilo || "nuevo"}`;
        if (o.tipo === "poligono") el("polygon", { points: pts(o.puntos), class: cls }, g);
        else if (o.tipo === "linea") el("polyline", { points: pts(o.puntos), class: cls + " ov-linea" }, g);
        else if (o.tipo === "punto") el("rect", { x: o.puntos[0][0] - 10, y: o.puntos[0][1] - 10, width: 20, height: 20, class: cls }, g);
        if (o.etiqueta) {
          const b = bbox(o.puntos);
          const t = o.etiqueta_en
            ? el("text", { x: o.etiqueta_en[0], y: o.etiqueta_en[1], class: `ov-etq ov-${o.estilo || "nuevo"}-t`, style: o.etiqueta_tam ? `font-size:${o.etiqueta_tam}px;stroke-width:${Math.max(2, o.etiqueta_tam / 4)}px` : undefined }, g, o.etiqueta)
            : o.tipo === "punto"
            ? el("text", { x: b.cx + 18, y: b.cy + 6, class: `ov-etq ov-${o.estilo || "nuevo"}-t`, style: "text-anchor:start" }, g, o.etiqueta)
            : o.tipo === "linea"
              ? el("text", { x: b.x0 + 10, y: b.y0 - 8, class: `ov-etq ov-${o.estilo || "nuevo"}-t`, style: "text-anchor:start" }, g, o.etiqueta)
              : el("text", { x: b.cx, y: b.h > 200 ? b.cy : b.y0 - 12, class: `ov-etq ov-${o.estilo || "nuevo"}-t` }, g, o.etiqueta);
          t.dataset.proy = p.id;
        }
      }
    }
  }

  /** Esconde líneas del plano importado que caen completas dentro de los recuadros de corrección. */
  function ocultarDetalle(g, rects) {
    if (!rects.length) return;
    for (const path of g.querySelectorAll("path")) {
      let b;
      try { b = path.getBBox(); } catch { continue; }
      if (!b.width && !b.height) continue;
      if (rects.some(({ rect: [x, y, w, h] }) => b.x >= x && b.y >= y && b.x + b.width <= x + w && b.y + b.height <= y + h)) path.remove();
    }
  }

  function dibujarAberturas(g, nivel) {
    for (const a of (S.casa.aberturas || []).filter((a) => a.nivel === nivel)) {
      if (a.tipo === "ventana") {
        const [[x1, y1], [x2, y2]] = [a.p1, a.p2];
        const L = Math.hypot(x2 - x1, y2 - y1), ux = (x2 - x1) / L, uy = (y2 - y1) / L, nx = -uy, ny = ux, e = (a.espesor || 15) / 2;
        const grupo = el("g", { class: "ventana" }, g);
        el("title", {}, grupo, a.nombre);
        el("polygon", { points: pts([[x1 + nx * e, y1 + ny * e], [x2 + nx * e, y2 + ny * e], [x2 - nx * e, y2 - ny * e], [x1 - nx * e, y1 - ny * e]]), class: "ventana-marco" }, grupo);
        if (a.subtipo === "corrediza") {
          const o = e / 3, k = 0.56;
          el("line", { x1: x1 + nx * o, y1: y1 + ny * o, x2: x1 + ux * L * k + nx * o, y2: y1 + uy * L * k + ny * o, class: "ventana-vidrio" }, grupo);
          el("line", { x1: x2 - nx * o, y1: y2 - ny * o, x2: x2 - ux * L * k - nx * o, y2: y2 - uy * L * k - ny * o, class: "ventana-vidrio" }, grupo);
        } else {
          el("line", { x1, y1, x2, y2, class: "ventana-vidrio" }, grupo);
        }
        continue;
      }
      dibujarEquipamiento(g, nivel, true, [a]);
    }
  }

  function dibujarEscaleras(g, nivel) {
    for (const e of S.casa.escaleras || []) {
      const modo = e.niveles?.[nivel];
      if (!modo) continue;
      const grupo = el("g", { class: "escalera" }, g);
      el("title", {}, grupo, e.nombre);
      const paso = (e.y_inicio - e.y_fin) / e.pedadas, cx = (e.x0 + e.x1) / 2;
      const visible = (y) => modo === "sube" ? y >= e.corte : y <= e.corte;
      for (let i = 0; i <= e.pedadas; i++) {
        const y = e.y_inicio - i * paso;
        if (modo === "baja" && !visible(y)) continue;
        el("line", { x1: e.x0, y1: y, x2: e.x1, y2: y, class: visible(y) ? "esc-linea" : "esc-oculta" }, grupo);
      }
      const yTope = e.y_tope ?? e.y_fin;
      const ySup = e.descanso ? e.descanso[1] : yTope;
      for (const x of [e.x0, e.x1]) {
        if (modo === "sube") {
          el("line", { x1: x, y1: e.y_inicio, x2: x, y2: e.corte, class: "esc-linea" }, grupo);
          el("line", { x1: x, y1: e.corte, x2: x, y2: ySup, class: "esc-oculta" }, grupo);
        } else {
          el("line", { x1: x, y1: e.corte, x2: x, y2: ySup, class: "esc-linea" }, grupo);
        }
      }
      const clsTope = modo === "sube" ? "esc-oculta" : "esc-linea";
      if (e.compensados) {
        const piv = e.gira === "este" ? [e.x1, e.y_fin] : [e.x0, e.y_fin];
        const ext = e.gira === "este" ? e.x0 : e.x1;
        const h = e.y_fin - yTope, w = e.x1 - e.x0;
        const puntos = [[ext, e.y_fin - h * 0.5], [ext, yTope], [e.gira === "este" ? e.x0 + w * 0.5 : e.x1 - w * 0.5, yTope]];
        for (const q of puntos) el("line", { x1: piv[0], y1: piv[1], x2: q[0], y2: q[1], class: clsTope }, grupo);
        el("line", { x1: e.x0, y1: yTope, x2: e.x1, y2: yTope, class: clsTope }, grupo);
      }
      if (e.descanso) {
        const [x, y, w, h] = e.descanso;
        el("rect", { x, y, width: w, height: h, class: clsTope === "esc-linea" ? "esc-descanso" : "esc-descanso oculta" }, grupo);
      }
      if (modo === "sube") {
        // línea de corte en zigzag a la altura del corte
        const zz = [[e.x0 - 6, e.corte + 14], [cx - 6, e.corte + 14], [cx + 6, e.corte - 2], [cx - 2, e.corte + 2], [cx + 10, e.corte - 14], [e.x1 + 6, e.corte - 14]];
        el("polyline", { points: pts(zz), class: "esc-corte" }, grupo);
        flecha(grupo, cx, e.y_inicio - paso / 2, cx, e.corte + 22, "SUBE");
      } else {
        const y0 = (e.descanso ? e.descanso[1] + e.descanso[3] / 2 : e.y_fin + paso / 2);
        flecha(grupo, cx, y0, cx, e.corte - 10, "BAJA", true);
      }
    }
  }

  function flecha(g, x1, y1, x2, y2, texto, textoArriba) {
    el("line", { x1, y1, x2, y2, class: "esc-flecha" }, g);
    el("circle", { cx: x1, cy: y1, r: 5, class: "esc-flecha-p" }, g);
    const ang = Math.atan2(y2 - y1, x2 - x1) * 180 / Math.PI;
    el("path", { d: "M-14,-8 L0,0 L-14,8", class: "esc-flecha", transform: `translate(${x2},${y2}) rotate(${ang})` }, g);
    const ty = textoArriba ? y1 - 14 : y1 + 26;
    el("text", { x: x1, y: ty, class: "esc-texto" }, g, texto);
  }

  function dibujarEscala(g, nivel) {
    const niv = S.casa.niveles.find((n) => n.id === nivel);
    const [vx, vy, vw, vh] = niv.viewBox;
    const x = vx + 70, y = vy + vh - 40;
    const grupo = el("g", { class: "escala" }, g);
    for (let i = 0; i < 5; i++) el("rect", { x: x + i * 100, y, width: 100, height: 10, class: i % 2 ? "esc-b" : "esc-n" }, grupo);
    for (const m of [0, 1, 2, 5]) el("text", { x: x + m * 100, y: y - 8 }, grupo, String(m));
    el("text", { x: x + 520, y: y + 10, style: "text-anchor:start" }, grupo, "m");
  }

  function dibujarEquipamiento(g, nivel, sueltos = true, lista = null) {
    for (const m of (lista || (S.casa.equipamiento || []).filter((m) => m.nivel === nivel && (m.fijo || sueltos)))) {
      const grupo = el("g", { class: `eq eq-${m.tipo}` }, g);
      el("title", {}, grupo, m.nombre);
      if (m.linea) {
        const [[x1, y1], [x2, y2]] = m.linea;
        if (m.tipo === "puerta-vaiven") {
          // hoja cerrada + barrido hacia los dos lados
          const L = Math.hypot(x2 - x1, y2 - y1);
          el("line", { x1, y1, x2, y2, class: "eq-linea" }, grupo);
          for (const sgn of [1, -1]) {
            const ox = x1 - (y2 - y1) * sgn, oy = y1 + (x2 - x1) * sgn;
            el("path", { d: `M${x2},${y2} A${L},${L} 0 0 ${sgn > 0 ? 1 : 0} ${ox},${oy}`, class: "eq-linea-f eq-vaiven" }, grupo);
          }
        } else if (m.tipo === "puerta-batiente") {
          // hoja abierta a 90° desde la bisagra (x1,y1) + arco de barrido
          const L = Math.hypot(x2 - x1, y2 - y1), sgn = m.abre || 1;
          const ox = x1 - (y2 - y1) * sgn, oy = y1 + (x2 - x1) * sgn;
          el("line", { x1, y1, x2: ox, y2: oy, class: "eq-linea" }, grupo);
          el("path", { d: `M${x2},${y2} A${L},${L} 0 0 ${sgn > 0 ? 1 : 0} ${ox},${oy}`, class: "eq-linea-f" }, grupo);
        } else if (m.tipo === "puerta-plegadiza") {
          // hojas plegadizas: la mitad pliega contra cada jamba, dibujadas entreabiertas a 60°
          const n = m.modulos || 4, porLado = Math.max(1, Math.round(n / 2));
          const L = Math.hypot(x2 - x1, y2 - y1), ux = (x2 - x1) / L, uy = (y2 - y1) / L;
          const hoja = L / n, sgn = m.abre || 1, ang = Math.PI / 3;
          const nx = -uy * sgn, ny = ux * sgn;
          el("line", { x1, y1, x2, y2, class: "eq-cerrada" }, grupo);
          for (const [sx, sy, dir] of [[x1, y1, 1], [x2, y2, -1]]) {
            const pts2 = [[sx, sy]];
            let cx = sx, cy = sy;
            for (let i = 0; i < porLado; i++) {
              const out = i % 2 === 0 ? 1 : -1;
              cx += dir * ux * hoja * Math.cos(ang) + nx * hoja * Math.sin(ang) * out;
              cy += dir * uy * hoja * Math.cos(ang) + ny * hoja * Math.sin(ang) * out;
              pts2.push([cx, cy]);
            }
            el("polyline", { points: pts(pts2), class: "eq-linea" }, grupo);
          }
        } else {
          el("line", { x1, y1, x2, y2, class: m.tipo === "porton" ? "eq-porton" : "eq-linea" }, grupo);
        }
        continue;
      }
      if (m.pos) {
        const t = el("g", { transform: `translate(${m.pos[0]},${m.pos[1]}) rotate(${m.rot || 0})` }, grupo);
        if (m.tipo === "inodoro") {
          el("rect", { x: -22, y: 10, width: 44, height: 18, rx: 3, class: "eq-cuerpo" }, t);
          el("ellipse", { cx: 0, cy: -10, rx: 18, ry: 24, class: "eq-cuerpo" }, t);
          el("ellipse", { cx: 0, cy: -12, rx: 11, ry: 15, class: "eq-linea-f" }, t);
        } else if (m.tipo === "bidet") {
          el("ellipse", { cx: 0, cy: -4, rx: 17, ry: 26, class: "eq-cuerpo" }, t);
          el("ellipse", { cx: 0, cy: -4, rx: 10, ry: 17, class: "eq-linea-f" }, t);
          el("circle", { cx: 0, cy: 14, r: 2.5, class: "eq-linea-f" }, t);
        }
        continue;
      }
      if (m.poligono) {
        el("polygon", { points: pts(m.poligono), class: "eq-cuerpo" }, grupo);
        const b = bbox(m.poligono);
        if (m.tipo === "ducha") {
          el("line", { x1: b.x0 + 8, y1: b.y1 - 8, x2: b.x1 - 8, y2: b.y0 + 8, class: "eq-linea-f eq-tenue" }, grupo);
          el("line", { x1: b.x0 + 18, y1: b.y0 + 18, x2: b.x1 - 8, y2: b.y1 - 8, class: "eq-linea-f eq-tenue" }, grupo);
          el("circle", { cx: b.cx + 4, cy: b.cy + 4, r: 4, class: "eq-linea-f" }, grupo);
        }
        continue;
      }
      const [x, y, w, h] = m.rect;
      el("rect", { x, y, width: w, height: h, rx: m.tipo === "bacha" ? 6 : m.tipo === "banera" ? 8 : 2, class: "eq-cuerpo" }, grupo);
      if (m.tipo === "ducha-panel") {
        el("line", { x1: x + 6, y1: y + h - 6, x2: x + w - 6, y2: y + 6, class: "eq-linea-f eq-tenue" }, grupo);
        el("line", { x1: x + 6, y1: y + 6, x2: x + w - 6, y2: y + h - 6, class: "eq-linea-f eq-tenue" }, grupo);
        el("circle", { cx: x + w / 2, cy: y + h / 2, r: 4, class: "eq-linea-f" }, grupo);
        if (m.panel) el("line", { x1: m.panel[0][0], y1: m.panel[0][1], x2: m.panel[1][0], y2: m.panel[1][1], class: "eq-vidrio" }, grupo);
      } else if (m.tipo === "banera") {
        el("rect", { x: x + 7, y: y + 7, width: w - 14, height: h - 14, rx: 14, class: "eq-linea-f" }, grupo);
        el("circle", { cx: x + w - 20, cy: y + h / 2, r: 3, class: "eq-linea-f" }, grupo);
      } else if (m.tipo === "placard") {
        el("line", { x1: x, y1: y, x2: x + w, y2: y + h, class: "eq-linea-f eq-tenue" }, grupo);
        el("line", { x1: x + w, y1: y, x2: x, y2: y + h, class: "eq-linea-f eq-tenue" }, grupo);
      }
      if (m.tipo === "anafe") {
        for (const [dx, dy] of [[.28, .28], [.72, .28], [.28, .72], [.72, .72]]) el("circle", { cx: x + w * dx, cy: y + h * dy, r: Math.min(w, h) * .16, class: "eq-linea-f" }, grupo);
      } else if (m.tipo === "bacha") {
        el("rect", { x: x + 5, y: y + 5, width: w - 10, height: h - 10, rx: 5, class: "eq-linea-f" }, grupo);
      } else if (m.tipo === "lavarropas") {
        el("circle", { cx: x + w / 2, cy: y + h / 2, r: Math.min(w, h) * .32, class: "eq-linea-f" }, grupo);
      } else if (m.tipo === "parrilla") {
        for (let i = 1; i < 6; i++) el("line", { x1: x + 8, y1: y + h * i / 6, x2: x + w - 8, y2: y + h * i / 6, class: "eq-linea-f" }, grupo);
      }
      const corto = { heladera: "Heladera", horno: "Horno", lavarropas: "", anafe: "", bacha: "", parrilla: "Parrilla", mesa: "Mesa", barra: "Barra", banera: "", "ducha-panel": "", placard: "PL" }[m.tipo];
      const txt = corto ?? (w > 120 || h > 120 ? m.nombre : "");
      if (txt) {
        const vertical = h > w * 2.2;
        el("text", { x: x + w / 2, y: y + h / 2, class: "eq-etq", transform: vertical ? `rotate(-90 ${x + w / 2} ${y + h / 2})` : null }, grupo, txt);
      }
    }
  }

  /** Dibuja una planta completa dentro de `svg`. */
  function dibujarPlanta(svg, nivel, opts = {}) {
    svg.innerHTML = "";
    const niv = S.casa.niveles.find((n) => n.id === nivel);
    const capas = opts.capas || S.capas;
    const raiz = el("g", {}, svg);
    if (capas.exterior || opts.mini) dibujarExterior(raiz, nivel, opts);
    if (niv.fantasma && S.svgs[niv.fantasma]) importar(S.svgs[niv.fantasma].muros, "ghost", raiz);
    if (nivel !== "techos") {
      dibujarAmbientes(el("g", {}, raiz), nivel, !opts.mini);
      if (opts.fase) opts.fase(raiz);
      const s = S.svgs[nivel];
      const corr = (S.casa.correcciones || []).filter((c) => c.nivel === nivel);
      if (s) {
        if (capas.pdf && !opts.mini) {
          const det = el("g", { class: "capa-pdf" }, raiz);
          importar(s.rellenos, "relleno-svg", det);
          importar(s.detalle, "detalle-svg", det);
          ocultarDetalle(det, corr.filter((c) => c.tipo === "ocultar-detalle"));
        }
        importar(s.muros, "muros", raiz);
        const g2 = el("g", {}, raiz);
        for (const c of corr) {
          const [x, y, w, h] = c.rect;
          if (c.tipo === "quitar-muro") el("rect", { x, y, width: w, height: h, class: "muro-quitado" }, g2);
          if (c.tipo === "agregar-muro") el("rect", { x, y, width: w, height: h, class: "muro-agregado" }, g2);
        }
        if (!opts.mini) dibujarEquipamiento(el("g", {}, raiz), nivel, capas.muebles !== false);
        dibujarAberturas(el("g", {}, raiz), nivel);
        if (!opts.mini) dibujarEscaleras(el("g", {}, raiz), nivel);
      }
    } else {
      dibujarTechos(el("g", {}, raiz));
    }
    if (opts.mini) return;
    if (capas.cotas) dibujarCotas(el("g", {}, raiz), nivel);
    dibujarEscala(el("g", {}, raiz), nivel);
    if (capas.proyectos) dibujarProyectos(el("g", {}, raiz), nivel);
    if (capas.etiquetas && nivel !== "techos") dibujarEtiquetas(el("g", {}, raiz), nivel);
    if (capas.desagues || capas.agua) dibujarDesagues(el("g", {}, raiz), nivel, capas);
    if (capas.electrica && nivel !== "techos") dibujarElectrica(el("g", { class: "capa-el" }, raiz), nivel);
    if (S.rev.on && (capas.revision || S.rev.borrador)) dibujarRevision(el("g", {}, raiz), nivel);
  }

  // ---------- plano interactivo ----------
  function renderPlano(resetView) {
    const svg = $("#plano");
    const niv = S.casa.niveles.find((n) => n.id === S.nivel);
    if (resetView || !S.view.w) { const [x, y, w, h] = niv.viewBox; S.view = { x, y, w, h }; }
    aplicarVista();
    dibujarPlanta(svg, S.nivel);
    svg.setAttribute("aria-label", `Plano: ${niv.nombre}`);
  }
  function aplicarVista() {
    const v = S.view;
    $("#plano").setAttribute("viewBox", `${v.x} ${v.y} ${v.w} ${v.h}`);
  }

  function armarZoom() {
    const svg = $("#plano");
    const zoomEn = (f, cx, cy) => {
      const v = S.view;
      const nw = Math.min(Math.max(v.w * f, 150), 4000);
      const k = nw / v.w;
      S.view = { x: cx - (cx - v.x) * k, y: cy - (cy - v.y) * k, w: nw, h: v.h * k };
      aplicarVista();
    };
    const aSVG = (cx, cy) => {
      const p = svg.createSVGPoint(); p.x = cx; p.y = cy;
      return p.matrixTransform(svg.getScreenCTM().inverse());
    };
    svg.addEventListener("wheel", (e) => {
      e.preventDefault();
      const p = aSVG(e.clientX, e.clientY);
      zoomEn(Math.exp(e.deltaY * 0.0015), p.x, p.y);
    }, { passive: false });

    const punteros = new Map();
    let arrastre = null, pinch = null, movido = false;
    let trazo = null;
    svg.addEventListener("pointerdown", (e) => {
      if (S.rev.marcando && punteros.size === 0) {
        const p0 = aSVG(e.clientX, e.clientY);
        trazo = { x0: p0.x, y0: p0.y, nodo: el("rect", { class: "rev-temp", x: p0.x, y: p0.y, width: 0, height: 0 }, svg) };
        svg.setPointerCapture(e.pointerId);
        movido = true;
        return;
      }
      punteros.set(e.pointerId, { x: e.clientX, y: e.clientY });
      movido = false;
      if (punteros.size === 1) arrastre = { x: e.clientX, y: e.clientY, view: { ...S.view } };
      if (punteros.size === 2) {
        const [a, b] = [...punteros.values()];
        pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), view: { ...S.view } };
        arrastre = null;
      }
    });
    svg.addEventListener("pointermove", (e) => {
      if (trazo) {
        const p1 = aSVG(e.clientX, e.clientY);
        const x = Math.min(trazo.x0, p1.x), y = Math.min(trazo.y0, p1.y);
        Object.assign(trazo, { x, y, w: Math.abs(p1.x - trazo.x0), h: Math.abs(p1.y - trazo.y0) });
        trazo.nodo.setAttribute("x", x); trazo.nodo.setAttribute("y", y);
        trazo.nodo.setAttribute("width", trazo.w); trazo.nodo.setAttribute("height", trazo.h);
        return;
      }
      if (!punteros.has(e.pointerId)) return;
      punteros.set(e.pointerId, { x: e.clientX, y: e.clientY });
      const rect = svg.getBoundingClientRect();
      const escala = Math.max(S.view.w / rect.width, S.view.h / rect.height);
      if (arrastre) {
        const dx = e.clientX - arrastre.x, dy = e.clientY - arrastre.y;
        if (Math.abs(dx) + Math.abs(dy) > 4) { movido = true; svg.classList.add("dragging"); svg.setPointerCapture(e.pointerId); }
        if (movido) { S.view = { ...arrastre.view, x: arrastre.view.x - dx * escala, y: arrastre.view.y - dy * escala }; aplicarVista(); }
      } else if (pinch && punteros.size === 2) {
        movido = true;
        const [a, b] = [...punteros.values()];
        const d = Math.hypot(a.x - b.x, a.y - b.y);
        S.view = { ...pinch.view };
        const c = aSVG((a.x + b.x) / 2, (a.y + b.y) / 2);
        zoomEn(pinch.d / d, c.x, c.y);
      }
    });
    const fin = (e) => {
      if (trazo) {
        const t = trazo; trazo = null;
        t.nodo.remove();
        if ((t.w || 0) > 15 && (t.h || 0) > 15) terminarMarca([t.x, t.y, t.w, t.h].map((v) => Math.round(v)));
        return;
      }
      punteros.delete(e.pointerId);
      if (punteros.size < 2) pinch = null;
      if (punteros.size === 0) { arrastre = null; svg.classList.remove("dragging"); }
    };
    svg.addEventListener("pointerup", fin);
    svg.addEventListener("pointercancel", fin);

    svg.addEventListener("click", (e) => {
      if (movido) return;
      if (!S.rev.marcando && clickElectrica(e, aSVG(e.clientX, e.clientY))) return;
      const t = e.target.closest("[data-rev],[data-amb],[data-art],[data-vent],[data-tramo],[data-cam]");
      if (!t) { S.sel = null; }
      else if (t.dataset.rev) S.sel = { tipo: "rev", id: t.dataset.rev };
      else if (t.dataset.art) S.sel = { tipo: "art", id: t.dataset.art };
      else if (t.dataset.tramo) S.sel = { tipo: "tramo", id: t.dataset.tramo };
      else if (t.dataset.cam) S.sel = { tipo: "cam", id: t.dataset.cam };
      else if (t.dataset.vent) S.sel = { tipo: "vent", id: t.dataset.vent };
      else S.sel = { tipo: "amb", id: t.dataset.amb };
      renderPlano(false);
      renderDetalle();
    });

    document.querySelector(".zoom").addEventListener("click", (e) => {
      const z = e.target.closest("button")?.dataset.zoom;
      if (!z) return;
      const v = S.view;
      if (z === "marcar") { modoMarcar(!S.rev.marcando); return; }
      if (z === "reset") renderPlano(true);
      else zoomEn(z === "in" ? 0.75 : 1.33, v.x + v.w / 2, v.y + v.h / 2);
    });
  }

  function tareasDe(p) {
    const t = p.tareas || [];
    return { total: t.length, hechas: t.filter((x) => x.estado === "hecha").length };
  }

  function renderDetalle() {
    const box = $("#detalle");
    const s = S.sel;
    if (!s) { box.innerHTML = `<p class="muted">Tocá un ambiente o un artefacto para ver sus datos.</p>`; return; }
    if (s.tipo === "rev") { detalleRevision(box, s.id); return; }
    if (s.tipo === "elec") {
      const p = ePunto(s.id);
      if (!p) { box.innerHTML = ""; return; }
      box.innerHTML = `<h3>${esc(p.id)} · ${esc(tipoNombre(p))}</h3>
        <span class="muted">${esc(lugarNombre(p.ambiente))} · ${esc(nivelNombre(p.nivel))}</span>
        <p>${esc(describirPunto(p))}</p>
        <p class="muted" style="font-size:13px">Se edita en la ficha que aparece sobre el plano.</p>`;
      return;
    }
    if (s.tipo === "amb") {
      const a = ambiente(s.id);
      if (!a) { box.innerHTML = ""; return; }
      const arts = S.desagues.artefactos.filter((x) => x.ambiente === a.id);
      const vents = S.desagues.ventilaciones.filter((x) => x.ambiente === a.id);
      const proys = S.proyectos.proyectos.filter((p) => (p.ambientes || []).includes(a.id));
      const elec = (S.elec?.puntos || []).filter((p) => p.ambiente === a.id);
      box.innerHTML = `
        <h3>${a.numero ? `<span class="muted">${a.numero} · </span>` : ""}${esc(a.nombre)}</h3>
        <span class="muted">${esc(nivelNombre(a.nivel))}${a.humedo ? " · local húmedo" : ""}</span>
        <dl>
          ${a.medidas ? `<dt>Medidas</dt><dd>${fmtM(a.medidas[0])} × ${fmtM(a.medidas[1])} m</dd>` : ""}
          ${a.area_m2 ? `<dt>Superficie</dt><dd>${fmtM(a.area_m2)} m²</dd>` : ""}
          ${a.cota_piso ? `<dt>Nivel de piso</dt><dd>${esc(a.cota_piso)} m</dd>` : ""}
        </dl>
        ${a.nota ? `<p>${esc(a.nota)}</p>` : ""}
        ${elec.length ? `<p style="margin:0 0 8px"><strong>Electricidad:</strong> ${resumenTipos(elec)}</p>` : ""}
        ${arts.length || vents.length ? `<strong>Instalaciones</strong><ul class="mini">${[...arts, ...vents].map((x) => `<li>${esc(x.nombre)} <span class="muted">(${esc(x.estado)})</span></li>`).join("")}</ul>` : ""}
        ${proys.length ? `<p style="margin-top:10px"><strong>Proyectos</strong></p><ul class="mini">${proys.map((p) => {
          const t = tareasDe(p);
          return `<li><a href="#proyectos">${esc(p.nombre)}</a> <span class="muted">· ${esc(p.estado)} · ${t.hechas}/${t.total} tareas</span></li>`;
        }).join("")}</ul>` : ""}`;
    } else {
      const lista = { art: S.desagues.artefactos, vent: S.desagues.ventilaciones, tramo: S.desagues.tramos, cam: S.desagues.camaras }[s.tipo] || [];
      const x = lista.find((y) => y.id === s.id);
      if (!x) { box.innerHTML = ""; return; }
      const a = x.ambiente ? ambiente(x.ambiente) : null;
      const des = { primario: "Cloaca primaria", secundario: "Desagüe secundario (a pileta de patio)", false: "No tiene" };
      box.innerHTML = `
        <h3>${esc(x.nombre)}</h3>
        <span class="muted">${esc(nivelNombre(x.nivel))}${a ? " · " + esc(a.nombre) : ""}</span>
        <dl>
          ${s.tipo === "art" ? `<dt>Desagüe</dt><dd>${des[String(x.desague)] || esc(x.desague)}</dd>` : ""}
          ${x.red ? `<dt>Red</dt><dd>${esc(x.red)}</dd>` : ""}
          ${x.diametro ? `<dt>Diámetro</dt><dd>${esc(x.diametro)}</dd>` : ""}
          ${x.pendiente ? `<dt>Pendiente</dt><dd>${esc(x.pendiente)}</dd>` : ""}
          ${x.fuente ? `<dt>Fuente</dt><dd>${esc((S.desagues.fuentes || []).find((f) => f.id === x.fuente)?.nombre || x.fuente)}</dd>` : ""}
          <dt>Estado</dt><dd>${{ plano: "Figura en el plano", estimado: "Estimado, a verificar", verificado: "Verificado en obra" }[x.estado] || esc(x.estado)}</dd>
        </dl>
        ${x.nota ? `<p>${esc(x.nota)}</p>` : ""}
        <p class="muted" style="font-size:13px">La posición es aproximada. Para corregirla, editá <code>data/desagues.json</code>.</p>`;
    }
  }

  // ---------- revisión (solo local, con tools/servidor.py) ----------
  async function cargarRevision() {
    if (location.hostname.endsWith("github.io") || S.ed.soloLectura || INICIO.nube) return;
    try {
      const r = await fetch("api/revision", { cache: "no-store" });
      if (!r.ok) return;
      S.rev.notas = (await r.json()).notas || [];
      S.rev.on = true;
    } catch { /* servidor sin API: modo solo lectura */ }
  }
  async function api(metodo, ruta, cuerpo) {
    const r = await fetch(ruta, { method: metodo, headers: { "Content-Type": "application/json" }, body: cuerpo ? JSON.stringify(cuerpo) : undefined });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.status);
    return r.json();
  }
  async function recargarRevision() {
    S.rev.notas = (await api("GET", "api/revision")).notas || [];
    renderRevisionPanel();
    renderPlano(false);
    renderDetalle();
  }

  function armarRevision() {
    if (!S.rev.on) return;
    $('[data-zoom="marcar"]').hidden = false;
    $("#revision").hidden = false;
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && (S.rev.marcando || S.rev.borrador)) { S.rev.borrador = null; modoMarcar(false); renderRevisionPanel(); renderPlano(false); }
    });
    $("#revision").addEventListener("click", async (e) => {
      const b = e.target.closest("[data-accion]");
      if (!b) return;
      const acc = b.dataset.accion;
      if (acc === "marcar") modoMarcar(true);
      else if (acc === "cancelar") { S.rev.borrador = null; renderRevisionPanel(); renderPlano(false); }
      else if (acc === "guardar") {
        const texto = $("#rev-texto").value.trim();
        if (!texto) { $("#rev-texto").focus(); return; }
        b.disabled = true;
        try {
          const nota = await api("POST", "api/revision", { ...S.rev.borrador, texto, contexto: contextoDe(S.rev.borrador) });
          S.rev.borrador = null;
          S.sel = { tipo: "rev", id: nota.id };
          await recargarRevision();
        } catch (err) { b.disabled = false; alert("No se pudo guardar: " + err.message); }
      } else if (acc === "ir") irANota(b.dataset.id);
    });
    renderRevisionPanel();
  }

  function modoMarcar(on) {
    S.rev.marcando = on;
    $("#plano").classList.toggle("marcando", on);
    $('[data-zoom="marcar"]').setAttribute("aria-pressed", String(on));
    renderRevisionPanel();
  }

  function terminarMarca(rect) {
    S.rev.borrador = { nivel: S.nivel, rect };
    modoMarcar(false);
    renderPlano(false);
    renderRevisionPanel();
    const t = $("#rev-texto");
    if (t) { t.focus(); t.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
  }

  /** Lo que hay dentro del recuadro, para que la nota tenga contexto al leerla después. */
  function contextoDe({ nivel, rect: [x, y, w, h] }) {
    const dentro = ([px, py]) => px >= x && px <= x + w && py >= y && py <= y + h;
    const cruza = (poly) => { const b = bbox(poly); return b.x0 < x + w && b.x1 > x && b.y0 < y + h && b.y1 > y; };
    const d = S.desagues;
    const enNivel = (o) => o.nivel === nivel;
    return {
      nivel_nombre: nivelNombre(nivel),
      ambientes: S.casa.ambientes.filter((a) => enNivel(a) && cruza(a.poligono)).map((a) => a.id),
      artefactos: d.artefactos.filter((o) => enNivel(o) && dentro(o.pos)).map((o) => o.id),
      camaras: d.camaras.filter((o) => enNivel(o) && dentro(o.pos)).map((o) => o.id),
      ventilaciones: d.ventilaciones.filter((o) => enNivel(o) && dentro(o.pos)).map((o) => o.id),
      tramos: d.tramos.filter((o) => enNivel(o) && o.puntos.some(dentro)).map((o) => o.id),
      electrica: (S.elec?.puntos || []).filter((o) => enNivel(o) && dentro(o.pos)).map((o) => o.id),
      proyectos: S.proyectos.proyectos.filter((p) => (p.overlay || []).some((o) => enNivel(o) && cruza(o.puntos))).map((p) => p.id),
      capas_visibles: Object.keys(S.capas).filter((k) => S.capas[k]),
    };
  }

  function dibujarRevision(g, nivel) {
    for (const n of S.rev.notas.filter((n) => n.nivel === nivel)) {
      const [x, y, w, h] = n.rect;
      const sel = S.sel?.tipo === "rev" && S.sel.id === n.id;
      const grupo = el("g", { class: `rev ${n.estado}${sel ? " sel" : ""}`, "data-rev": n.id }, g);
      el("rect", { x, y, width: w, height: h, class: "rev-box" }, grupo);
      el("circle", { cx: x, cy: y, r: 20, class: "rev-badge" }, grupo);
      el("text", { x, y, class: "rev-n" }, grupo, n.n);
      el("title", {}, grupo, n.texto);
    }
    const b = S.rev.borrador;
    if (b && b.nivel === nivel) el("rect", { x: b.rect[0], y: b.rect[1], width: b.rect[2], height: b.rect[3], class: "rev-temp" }, g);
  }

  function renderRevisionPanel() {
    const box = $("#revision");
    if (!S.rev.on) return;
    const abiertas = S.rev.notas.filter((n) => n.estado !== "resuelta");
    const resueltas = S.rev.notas.filter((n) => n.estado === "resuelta");
    const item = (n) => `<li><button type="button" data-accion="ir" data-id="${n.id}" class="rev-item ${n.estado}">
        <span class="rev-chip">${n.n}</span><span><span class="muted">${esc(nivelNombre(n.nivel))} · </span>${esc(n.texto.length > 80 ? n.texto.slice(0, 80) + "…" : n.texto)}</span></button></li>`;
    let h = `<h2 class="label">Revisión <span class="muted" style="text-transform:none;letter-spacing:0">· solo local</span></h2>`;
    if (S.rev.borrador) {
      h += `<p style="margin:0 0 6px;font-size:13px"><strong>¿Qué está mal en este recuadro?</strong> <span class="muted">(${esc(nivelNombre(S.rev.borrador.nivel))})</span></p>
        <textarea id="rev-texto" rows="4" placeholder="Ej.: la pileta de patio está del otro lado del baño, al lado de la puerta"></textarea>
        <div class="rev-acciones"><button type="button" class="btn primario" data-accion="guardar">Guardar marca</button><button type="button" class="btn" data-accion="cancelar">Cancelar</button></div>`;
    } else if (S.rev.marcando) {
      h += `<p class="aviso" style="margin:0">Arrastrá sobre el plano para dibujar un recuadro. <kbd>Esc</kbd> para cancelar.</p>`;
    } else {
      h += `<button type="button" class="btn primario" data-accion="marcar" style="width:100%">✎ Marcar un error en el plano</button>`;
    }
    if (abiertas.length) h += `<p class="t-grupo">Abiertas (${abiertas.length})</p><ul class="rev-lista">${abiertas.map(item).join("")}</ul>`;
    if (resueltas.length) h += `<details><summary class="t-grupo" style="cursor:pointer">Resueltas (${resueltas.length})</summary><ul class="rev-lista">${resueltas.map(item).join("")}</ul></details>`;
    if (!S.rev.notas.length && !S.rev.borrador) h += `<p class="muted" style="font-size:13px;margin:8px 0 0">Las marcas se guardan en <code>revision/notas.json</code>. Después pedime "tomá las marcas" y las reviso.</p>`;
    box.innerHTML = h;
  }

  function irANota(id) {
    const n = S.rev.notas.find((x) => x.id === id);
    if (!n) return;
    S.sel = { tipo: "rev", id };
    if (S.nivel !== n.nivel) { S.nivel = n.nivel; store.set("nivel", S.nivel); history.replaceState(null, "", `#plano/${S.nivel}`); renderNiveles(); }
    const [x, y, w, h] = n.rect;
    const m = Math.max(w, h) * 1.2 + 200;
    const rect = $("#plano").getBoundingClientRect();
    const ratio = rect.height / rect.width || 1;
    const vw = Math.max(m, m / ratio), vh = vw * ratio;
    S.view = { x: x + w / 2 - vw / 2, y: y + h / 2 - vh / 2, w: vw, h: vh };
    renderPlano(false);
    renderDetalle();
  }

  function detalleRevision(box, id) {
    const n = S.rev.notas.find((x) => x.id === id);
    if (!n) { box.innerHTML = ""; return; }
    const c = n.contexto || {};
    const nombres = (ids, lista, campo = "nombre") => (ids || []).map((i) => lista.find((o) => o.id === i)?.[campo] || i);
    const cosas = [
      ...nombres(c.ambientes, S.casa.ambientes),
      ...nombres(c.artefactos, S.desagues.artefactos),
      ...nombres(c.camaras, S.desagues.camaras),
      ...nombres(c.tramos, S.desagues.tramos),
      ...nombres(c.proyectos, S.proyectos.proyectos),
    ];
    box.innerHTML = `
      <h3><span class="rev-chip">${n.n}</span> Marca de revisión</h3>
      <span class="muted">${esc(nivelNombre(n.nivel))} · ${esc(n.creada.replace("T", " "))} · ${n.estado === "resuelta" ? "resuelta" : "abierta"}</span>
      <p style="white-space:pre-wrap">${esc(n.texto)}</p>
      ${n.respuesta ? `<p class="aviso" style="border-left-color:var(--ok)"><strong>Respuesta:</strong> ${esc(n.respuesta)}</p>` : ""}
      ${cosas.length ? `<p class="muted" style="font-size:12px;margin:6px 0">Dentro del recuadro: ${cosas.map(esc).join(", ")}</p>` : ""}
      <textarea id="rev-edit" rows="3">${esc(n.texto)}</textarea>
      <div class="rev-acciones">
        <button type="button" class="btn" data-rev-acc="editar">Guardar texto</button>
        <button type="button" class="btn" data-rev-acc="estado">${n.estado === "resuelta" ? "Reabrir" : "Marcar resuelta"}</button>
        <button type="button" class="btn peligro" data-rev-acc="borrar">Borrar</button>
      </div>`;
    box.onclick = async (e) => {
      const acc = e.target.closest("[data-rev-acc]")?.dataset.revAcc;
      if (!acc) return;
      try {
        if (acc === "editar") await api("PUT", `api/revision/${n.id}`, { texto: $("#rev-edit").value.trim() || n.texto });
        if (acc === "estado") await api("PUT", `api/revision/${n.id}`, { estado: n.estado === "resuelta" ? "abierta" : "resuelta" });
        if (acc === "borrar") {
          if (!confirm(`¿Borrar la marca ${n.n}?`)) return;
          await api("DELETE", `api/revision/${n.id}`);
          S.sel = null;
        }
        await recargarRevision();
      } catch (err) { alert("No se pudo guardar: " + err.message); }
    };
  }

  // ---------- electricidad: relevamiento ----------
  const EL_TIPOS = {
    luz: { nombre: "Luz", pref: "L", uno: "luz", varios: "luces", cada: "cada luz" },
    enchufe: { nombre: "Enchufe", pref: "E", uno: "enchufe", varios: "enchufes", cada: "cada enchufe" },
    tecla: { nombre: "Tecla", pref: "T", uno: "tecla", varios: "teclas", cada: "cada placa de teclas" },
    otro: { nombre: "Otro", pref: "X", uno: "otro", varios: "otros", cada: "cada cosa eléctrica (aire, termotanque, tablero, timbre…)" },
  };
  const SUBTIPOS = [
    ["tablero", "Tablero (térmicas)", "TG"], ["medidor", "Medidor", "M"], ["aire", "Aire acondicionado", "AA"],
    ["termotanque", "Termotanque eléctrico", "TT"], ["horno", "Horno / anafe eléctrico", "H"], ["extractor", "Extractor / campana", "Ex"],
    ["ventilador", "Ventilador de techo", "V"], ["bomba", "Bomba de agua", "B"], ["porton", "Portón eléctrico", "P"],
    ["timbre", "Timbre / portero", "Ti"], ["tv", "Antena / TV", "TV"], ["datos", "Internet / datos", "D"],
    ["telefono", "Teléfono", "Tel"], ["alarma", "Alarma / cámaras", "Al"], ["caja", "Caja de paso", "CP"], ["otro", "Otro", "?"],
  ];
  const SIN_CONSUMO = ["tablero", "medidor", "tv", "datos", "telefono", "caja"];
  const MONTAJES = [["techo", "Techo"], ["pared", "Aplique"], ["embutido", "Spot"], ["exterior", "Exterior"], ["tira", "Tira LED"]];
  const ALTURAS = [["zocalo", "Zócalo"], ["media", "Media"], ["mesada", "Mesada"], ["alta", "Alta"]];
  const SI_NO = [[true, "Sí"], [false, "No"], [null, "Sin probar"]];
  const SI_NO_SE = [["si", "Sí"], ["no", "No"], [null, "No sé"]];
  const COLORES_CIRC = ["#4e79a7", "#f28e2b", "#e15759", "#76b7b2", "#59a14f", "#edc948", "#b07aa1", "#ff9da7", "#9c755f", "#17becf"];
  const PLACEHOLDER = { luz: "Ej.: luz de la mesada", enchufe: "Ej.: enchufe de la heladera", tecla: "Ej.: tecla al lado de la puerta", otro: "Ej.: aire del dormitorio" };
  const ICONOS = {
    luz: `<svg viewBox="-12 -12 24 24" aria-hidden="true"><circle r="8.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M-6,-6L6,6M-6,6L6,-6" stroke="currentColor" stroke-width="2"/></svg>`,
    enchufe: `<svg viewBox="-12 -12 24 24" aria-hidden="true"><rect x="-10" y="-7.5" width="20" height="15" rx="5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M-3.5,-3.5V2M3.5,-3.5V2" stroke="currentColor" stroke-width="2.4"/></svg>`,
    tecla: `<svg viewBox="-12 -12 24 24" aria-hidden="true"><rect x="-6.5" y="-10" width="13" height="20" rx="2.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M0,-5V5" stroke="currentColor" stroke-width="2.6"/></svg>`,
    otro: `<svg viewBox="-12 -12 24 24" aria-hidden="true"><rect x="-10.5" y="-7.5" width="21" height="15" rx="3" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="-4.5" r="1.7" fill="currentColor"/><circle r="1.7" fill="currentColor"/><circle cx="4.5" r="1.7" fill="currentColor"/></svg>`,
    circuito: `<svg viewBox="-12 -12 24 24" aria-hidden="true"><path d="M2,-11L-6.5,1.5H0L-2,11L6.5,-1.5H0Z" fill="currentColor"/></svg>`,
    deshacer: `<svg viewBox="-12 -12 24 24" aria-hidden="true"><path d="M-7,-2H3A5,5 0 0 1 3,8H-2" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/><path d="M-3,-6.5L-7.5,-2L-3,2.5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  };

  const ePunto = (id) => S.elec.puntos.find((p) => p.id === id);
  const eCirc = (id) => S.elec.circuitos.find((c) => c.id === id);
  const subtipo = (k) => SUBTIPOS.find((s) => s[0] === k) || SUBTIPOS[SUBTIPOS.length - 1];
  const tipoNombre = (p) => p.tipo === "otro" ? subtipo(p.subtipo)[1] : EL_TIPOS[p.tipo]?.nombre || p.tipo;
  const nivelCorto = (id) => S.casa.niveles.find((n) => n.id === id)?.corto || id;
  const lugarNombre = (id) => ambiente(id)?.nombre || S.casa.zonas.find((z) => z.id === id)?.nombre || "Sin ambiente";
  /** Teclas (y cuál de sus puntos) que prenden el punto `id`. */
  const teclasDe = (id) => S.elec.puntos.filter((t) => t.tipo === "tecla")
    .flatMap((t) => (t.modulos || []).map((m, i) => ({ t, i, m }))).filter((x) => (x.m.controla || []).includes(id));
  const refTecla = ({ t, i }) => t.id + ((t.modulos || []).length > 1 ? `·${i + 1}` : "");
  /** Circuito del punto; una tecla sin circuito propio toma el de lo que prende. */
  function circuitoDe(p) {
    if (p.circuito || p.tipo !== "tecla") return p.circuito || null;
    for (const m of p.modulos || []) for (const id of m.controla || []) { const c = ePunto(id)?.circuito; if (c) return c; }
    return null;
  }
  const plural = (n, t) => `${n} ${n === 1 ? EL_TIPOS[t].uno : EL_TIPOS[t].varios}`;
  const resumenTipos = (lista) => Object.keys(EL_TIPOS).map((t) => [t, lista.filter((p) => p.tipo === t).length]).filter(([, n]) => n).map(([t, n]) => plural(n, t)).join(" · ");
  const ahoraLocal = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19); };

  function normalizarElec(d) {
    d.general = d.general || {};
    d.circuitos = Array.isArray(d.circuitos) ? d.circuitos : [];
    d.puntos = Array.isArray(d.puntos) ? d.puntos : [];
    d.circuitos.forEach((c, i) => { c.color = c.color || COLORES_CIRC[i % COLORES_CIRC.length]; });
    for (const p of d.puntos) if (p.tipo === "tecla") {
      p.modulos = Array.isArray(p.modulos) && p.modulos.length ? p.modulos : [{ controla: [] }];
      for (const m of p.modulos) m.controla = Array.isArray(m.controla) ? m.controla : [];
    }
    return d;
  }

  async function cargarElectrica() {
    const vacio = { actualizado: null, general: {}, circuitos: [], puntos: [], pendiente_relevar: [] };
    const pub = normalizarElec(await cargarJSON("data/electrica.json").catch(() => vacio));
    S.ed.publicado = pub;
    if (S.ed.soloLectura) { S.elec = pub; return; }
    if (INICIO.nube) {
      // artifact de Claude: se guarda en la base de la página (se conecta al terminar de armar)
      if (window.claude?.use) {
        S.elec = { ...structuredClone(pub), general: {}, circuitos: [], puntos: [] };
        Object.assign(S.ed, { nube: true, listo: false, estado: "conectando", sync: new Map(), vistos: new Set() });
      } else {
        S.elec = pub;
        Object.assign(S.ed, { soloLectura: true, motivo: "Solo para mirar: esta página no tiene dónde guardar." });
      }
      return;
    }
    if (!location.hostname.endsWith("github.io")) {
      try {
        const r = await fetch("api/electrica", { cache: "no-store" });
        if (r.ok) { S.ed.api = true; S.ed.estado = "ok"; S.elec = normalizarElec(await r.json()); return; }
      } catch { /* sin servidor local: se usa un borrador en el dispositivo */ }
    }
    const b = store.get("electrica-borrador", null);
    if (b?.datos?.puntos && b.datos.actualizado !== pub.actualizado) {
      S.elec = normalizarElec(b.datos);
      S.ed.borrador = true;
      S.ed.baseBorrador = b.base ?? null;
      S.ed.estado = "local";
    } else {
      if (b) store.del("electrica-borrador"); // ya está publicado tal cual
      S.elec = structuredClone(pub);
    }
  }

  /** Aplica un cambio con posibilidad de deshacer y lo guarda. */
  function cambiar(fn) {
    S.ed.deshacer.push(JSON.stringify(S.elec));
    if (S.ed.deshacer.length > 80) S.ed.deshacer.shift();
    fn();
    guardarElec();
  }
  function guardarElec() {
    S.elec.actualizado = ahoraLocal();
    if (S.ed.nube) { programarNube(); return; }
    if (!S.ed.api) {
      if (!S.ed.borrador) { S.ed.borrador = true; S.ed.baseBorrador = S.ed.publicado?.actualizado ?? null; }
      store.set("electrica-borrador", { base: S.ed.baseBorrador, datos: S.elec });
      S.ed.estado = "local";
      return;
    }
    S.ed.estado = "guardando";
    clearTimeout(S.ed.timer);
    S.ed.timer = setTimeout(() => {
      S.ed.cola = S.ed.cola.then(() => api("PUT", "api/electrica", S.elec))
        .then(() => { S.ed.estado = "ok"; }, (err) => { S.ed.estado = "error"; S.ed.error = String(err.message || err); })
        .then(() => { renderEstadoElec(); renderBanner(); });
    }, 300);
  }
  function deshacer() {
    const prev = S.ed.deshacer.pop();
    if (!prev) return;
    S.elec = JSON.parse(prev);
    validarSeleccion();
    guardarElec();
    refrescarElec();
  }
  /** Suelta la selección o el modo si el punto o el circuito ya no existe. */
  function validarSeleccion() {
    if (S.sel?.tipo === "elec" && !ePunto(S.sel.id)) S.sel = null;
    if (S.ed.modo && !(S.ed.modo.tecla ? ePunto(S.ed.modo.tecla) : S.ed.modo.id && (ePunto(S.ed.modo.id) || eCirc(S.ed.modo.id)))) S.ed.modo = null;
  }

  // --- guardado en la página (base de datos del artifact de Claude) ---
  // Un documento por punto (puntos/L1) y por circuito (circuitos/C1), más meta/general.
  // Se guarda solo lo que cambió, de a una escritura por vez. Lo que llega de la base
  // (otro dispositivo, o Claude desde el chat) se limpia antes de usarlo: no es confiable.
  const ID_OK = /^[A-Za-z0-9_.~:@+-]{1,60}$/;
  const HEX = /^#[0-9a-fA-F]{6}$/;
  const estable = (v) => JSON.stringify(v, (k, x) => x && typeof x === "object" && !Array.isArray(x)
    ? Object.fromEntries(Object.keys(x).sort().map((c) => [c, x[c]])) : x);
  const deLista = (v, ops, def = null) => ops.some(([k]) => k === v) ? v : def;
  const texto = (v, max) => typeof v === "string" && v.trim() ? v.trim().slice(0, max) : undefined;

  function limpiarPunto(id, d) {
    if (!d || typeof d !== "object" || !ID_OK.test(id) || !EL_TIPOS[d.tipo]) return null;
    if (!S.casa.niveles.some((n) => n.id === d.nivel && n.id !== "techos")) return null;
    if (!Array.isArray(d.pos) || d.pos.length !== 2 || !d.pos.every((v) => Number.isFinite(v) && Math.abs(v) < 1e5)) return null;
    const p = { id, tipo: d.tipo, nivel: d.nivel, ambiente: typeof d.ambiente === "string" && ID_OK.test(d.ambiente) ? d.ambiente : null,
      pos: d.pos.map((v) => Math.round(v)) };
    if (p.tipo === "luz") p.montaje = deLista(d.montaje, MONTAJES);
    if (p.tipo === "enchufe") Object.assign(p, { bocas: Number.isInteger(d.bocas) && d.bocas >= 1 && d.bocas <= 9 ? d.bocas : 1,
      tierra: deLista(d.tierra, SI_NO_SE), altura: deLista(d.altura, ALTURAS) });
    if (p.tipo === "tecla") {
      const mods = Array.isArray(d.modulos) ? d.modulos.slice(0, 12) : [];
      p.modulos = (mods.length ? mods : [{}]).map((m) => ({
        controla: [...new Set((Array.isArray(m?.controla) ? m.controla : []).filter((x) => typeof x === "string" && ID_OK.test(x) && x !== id))].slice(0, 60) }));
    }
    if (p.tipo === "tecla") {
      const e = Number.isInteger(d.enchufes) && d.enchufes >= 1 && d.enchufes <= 3 ? d.enchufes : 0;
      if (e) Object.assign(p, { enchufes: e, tierra: deLista(d.tierra, SI_NO_SE) });
    }
    if (p.tipo === "otro") p.subtipo = deLista(d.subtipo, SUBTIPOS, "otro");
    p.circuito = typeof d.circuito === "string" && ID_OK.test(d.circuito) ? d.circuito : null;
    p.funciona = deLista(d.funciona, SI_NO);
    const nombre = texto(d.nombre, 120), nota = texto(d.nota, 2000);
    if (nombre) p.nombre = nombre;
    if (nota) p.nota = nota;
    return p;
  }
  function limpiarCirc(id, d) {
    if (!d || typeof d !== "object" || !ID_OK.test(id)) return null;
    return { id, nombre: texto(d.nombre, 120) || "", proteccion: texto(d.proteccion, 120) || "",
      diferencial: deLista(d.diferencial, SI_NO), nota: texto(d.nota, 2000) || "",
      color: typeof d.color === "string" && HEX.test(d.color) ? d.color : COLORES_CIRC[(parseInt(id.replace(/\D/g, ""), 10) || 0) % COLORES_CIRC.length] };
  }
  function limpiarGeneral(g) {
    g = g && typeof g === "object" ? g : {};
    return { suministro: deLista(g.suministro, [["monofasico"], ["trifasico"]]), disyuntor: deLista(g.disyuntor, SI_NO_SE),
      puesta_a_tierra: deLista(g.puesta_a_tierra, SI_NO_SE), potencia_contratada: texto(g.potencia_contratada, 120) || null,
      nota: texto(g.nota, 2000) || null };
  }
  /** Documento ya limpio para una clave (puntos/L1, circuitos/C1, meta/general), o null. */
  function limpiarDoc(k, d) {
    const [col, id] = k.split("/");
    if (col === "puntos") return limpiarPunto(id, d);
    if (col === "circuitos") return limpiarCirc(id, d);
    const g = limpiarGeneral(d?.general);
    return Object.values(g).some((v) => v != null) ? { general: g } : null;
  }
  function valorLocal(k) {
    const [col, id] = k.split("/");
    const x = col === "puntos" ? ePunto(id) : col === "circuitos" ? eCirc(id) : { general: S.elec.general };
    const c = x && limpiarDoc(k, x);
    return c ? estable(c) : null;
  }
  /** Cómo deberían quedar los documentos según lo que hay en pantalla. */
  function estadoNube() {
    const m = new Map();
    for (const p of S.elec.puntos) m.set("puntos/" + p.id, null);
    for (const c of S.elec.circuitos) m.set("circuitos/" + c.id, null);
    m.set("meta/general", null);
    for (const k of m.keys()) m.set(k, valorLocal(k));
    for (const [k, v] of m) if (v === null) m.delete(k);
    return m;
  }

  async function conectarNube() {
    S.ed.timerCarga = setTimeout(() => { if (!S.ed.listo && S.ed.nube) { S.ed.estado = "lento"; renderElecUI(); } }, 10000);
    let db = null;
    try { db = await window.claude.use("db"); } catch { db = null; }
    if (!db) return sinNube("Solo para mirar: no se pudo conectar con lo guardado en esta página.");
    S.ed.db = db;
    const error = (e) => perderNube(e);
    for (const col of ["puntos", "circuitos"]) {
      db.collection(col).onSnapshot((snap) => {
        let cambio = false;
        for (const ch of snap.docChanges()) cambio = aplicarRemoto(`${col}/${ch.doc.id}`, ch.type === "removed" ? null : ch.doc.data()) || cambio;
        recibido(col, snap.metadata, cambio);
      }, error);
    }
    db.doc("meta/general").onSnapshot((snap) => recibido("meta", snap.metadata, aplicarRemoto("meta/general", snap.exists ? snap.data() : null)), error);
  }
  function recibido(col, meta, cambio) {
    if (!meta.fromCache) S.ed.vistos.add(col);
    if (!S.ed.listo && S.ed.vistos.size === 3) {
      S.ed.listo = true;
      clearTimeout(S.ed.timerCarga);
      if (S.ed.estado === "conectando" || S.ed.estado === "lento") S.ed.estado = "ok";
      cambio = true;
    }
    if (cambio) refrescarRemoto();
  }
  /** Aplica un documento que llegó de la base. Si ese punto tiene cambios sin guardar acá, ganan los de acá. */
  function aplicarRemoto(k, datos) {
    const limpio = datos == null ? null : limpiarDoc(k, datos);
    const nuevo = limpio ? estable(limpio) : null, local = valorLocal(k);
    if (local !== (S.ed.sync.get(k) ?? null)) return false;
    if (nuevo === null) S.ed.sync.delete(k); else S.ed.sync.set(k, nuevo);
    if (local === nuevo) return false;
    const [col, id] = k.split("/");
    if (col === "meta") S.elec.general = limpio ? limpio.general : {};
    else {
      const lista = S.elec[col], i = lista.findIndex((x) => x.id === id);
      if (!limpio) { if (i >= 0) lista.splice(i, 1); } else if (i >= 0) lista[i] = limpio; else lista.push(limpio);
    }
    // deshacer volvería a una copia sin este cambio y lo pisaría
    S.ed.deshacer = [];
    validarSeleccion();
    return true;
  }
  function refrescarRemoto() {
    renderPlano(false); renderDetalle(); renderLeyenda();
    if (campoActivo()) { S.ed.renderPendiente = true; return; } // no pisar lo que se está escribiendo
    renderElecUI();
  }
  const campoActivo = () => { const f = document.activeElement; return !!f && /^(INPUT|TEXTAREA|SELECT)$/.test(f.tagName) && !!f.closest("#el-ui, #el-panel"); };

  function programarNube() {
    if (!S.ed.listo || S.ed.soloLectura) return;
    S.ed.estado = "guardando";
    S.ed.pendiente = true;
    clearTimeout(S.ed.timer);
    S.ed.timer = setTimeout(() => {
      S.ed.cola = S.ed.cola.then(escribirNube).then(() => { renderEstadoElec(); renderBanner(); });
    }, 400);
  }
  async function escribirNube() {
    if (S.ed.soloLectura) return;
    S.ed.pendiente = false;
    const quiero = estadoNube();
    try {
      for (const k of new Set([...quiero.keys(), ...S.ed.sync.keys()])) {
        const v = quiero.get(k) ?? null;
        if (v === (S.ed.sync.get(k) ?? null)) continue;
        const ref = S.ed.db.doc(k);
        const escribir = () => v === null ? ref.delete() : ref.set(JSON.parse(v));
        try { await escribir(); } catch (e) {
          if (e?.code !== "unavailable") throw e;
          await new Promise((r) => setTimeout(r, 800 + Math.random() * 1200));
          await escribir();
        }
        if (v === null) S.ed.sync.delete(k); else S.ed.sync.set(k, v);
      }
      S.ed.estado = S.ed.pendiente ? "guardando" : "ok";
    } catch (e) {
      const c = e?.code;
      if (["invalid_argument", "revoked", "not_granted", "capability_disabled", "capability_removed"].includes(c)) {
        perderNube(e, "Solo para mirar: no se pudo guardar en esta página. Lo último que cambiaste no quedó guardado.");
        return;
      }
      S.ed.estado = "error";
      S.ed.error = { quota_exceeded: "se llenó el espacio de la página", resource_exhausted: "demasiados cambios seguidos", unavailable: "sin conexión" }[c] || e?.message || String(e);
    }
  }
  function sinNube(motivo) {
    clearTimeout(S.ed.timerCarga);
    S.elec = structuredClone(S.ed.publicado);
    Object.assign(S.ed, { nube: false, soloLectura: true, motivo, herramienta: null, modo: null, estado: "" });
    S.sel = null;
    refrescarElec();
  }
  function perderNube(e, motivo) {
    if (S.ed.soloLectura) return;
    clearTimeout(S.ed.timerCarga);
    if (!S.ed.listo) return sinNube("Solo para mirar: no se pudo leer lo guardado en esta página.");
    Object.assign(S.ed, { soloLectura: true, herramienta: null, modo: null, estado: "",
      motivo: motivo || "Solo para mirar: se cortó la conexión con lo guardado. Lo que cambies ahora no se guarda." });
    console.warn("db:", e?.code, e?.message);
    refrescarElec();
  }

  // --- ubicación ---
  function dentroPoly([x, y], poly) {
    let c = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i], [xj, yj] = poly[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c;
    }
    return c;
  }
  /** Ambiente (o zona exterior) donde cae un punto. Sobre un muro, el ambiente más cercano. */
  function lugarEn(nivel, pos) {
    const ambs = S.casa.ambientes.filter((a) => a.nivel === nivel);
    const area = (a) => { const b = bbox(a.poligono); return b.w * b.h; };
    const dentro = ambs.filter((a) => dentroPoly(pos, a.poligono)).sort((a, b) => area(a) - area(b));
    if (dentro.length) return dentro[0].id;
    if (nivel === "pb") {
      const z = S.casa.zonas.find((z) => z.tipo !== "lote" && dentroPoly(pos, z.poligono));
      if (z) return z.id;
    }
    let mejor = null, dmin = 40;
    for (const a of ambs) {
      const b = bbox(a.poligono);
      const d = Math.hypot(Math.max(b.x0 - pos[0], 0, pos[0] - b.x1), Math.max(b.y0 - pos[1], 0, pos[1] - b.y1));
      if (d < dmin) { dmin = d; mejor = a.id; }
    }
    return mejor;
  }

  // --- altas y bajas ---
  function nuevoId(tipo) {
    const pref = EL_TIPOS[tipo].pref, re = new RegExp(`^${pref}(\\d+)$`);
    return pref + (Math.max(0, ...S.elec.puntos.map((p) => +(re.exec(p.id)?.[1] || 0))) + 1);
  }
  function crearPunto(tipo, pos) {
    const amb = lugarEn(S.nivel, pos);
    const p = { id: nuevoId(tipo), tipo, nivel: S.nivel, ambiente: amb, pos };
    if (tipo === "luz") p.montaje = S.casa.zonas.some((z) => z.id === amb) ? "exterior" : "techo";
    if (tipo === "enchufe") Object.assign(p, { bocas: 1, tierra: null, altura: null });
    if (tipo === "tecla") p.modulos = [{ controla: [] }];
    if (tipo === "otro") p.subtipo = S.ed.ultimoSubtipo || "otro";
    Object.assign(p, { circuito: null, funciona: null });
    S.elec.puntos.push(p);
    return p;
  }
  function borrarPunto(id) {
    cambiar(() => {
      S.elec.puntos = S.elec.puntos.filter((p) => p.id !== id);
      for (const t of S.elec.puntos) for (const m of t.modulos || []) m.controla = m.controla.filter((x) => x !== id);
    });
    if (S.sel?.id === id) S.sel = null;
    if (S.ed.modo?.tecla === id || S.ed.modo?.id === id) S.ed.modo = null;
  }
  function agregarCircuito() {
    let c;
    cambiar(() => {
      const C = S.elec.circuitos;
      const n = Math.max(0, ...C.map((x) => +(/^C(\d+)$/.exec(x.id)?.[1] || 0))) + 1;
      const libre = COLORES_CIRC.find((col) => !C.some((x) => x.color === col)) || COLORES_CIRC[C.length % COLORES_CIRC.length];
      c = { id: `C${n}`, nombre: "", proteccion: "", diferencial: null, color: libre };
      C.push(c);
    });
    return c;
  }
  async function borrarCircuito(id) {
    const n = S.elec.puntos.filter((p) => p.circuito === id).length;
    if (n && !await preguntar(`¿Borrar el circuito ${id}? ${n === 1 ? "El punto marcado queda" : `Los ${n} puntos marcados quedan`} sin circuito.`, `Borrar ${id}`)) return;
    if (!eCirc(id)) return;
    cambiar(() => {
      S.elec.circuitos = S.elec.circuitos.filter((c) => c.id !== id);
      for (const p of S.elec.puntos) if (p.circuito === id) p.circuito = null;
    });
    if (S.ed.modo?.id === id) S.ed.modo = null;
    refrescarElec();
  }

  // --- dibujo en el plano ---
  function simbolo(g, p) {
    if (p.tipo === "luz") {
      if (p.montaje === "tira") { el("rect", { x: -20, y: -7, width: 40, height: 14, rx: 7, class: "el-cuerpo" }, g); return 15; }
      const r = p.montaje === "embutido" ? 11 : 14, k = r * 0.68;
      el("circle", { r, class: "el-cuerpo" }, g);
      el("path", { d: `M${-k},${-k}L${k},${k}M${-k},${k}L${k},${-k}`, class: "el-glifo" }, g);
    } else if (p.tipo === "enchufe") {
      el("rect", { x: -15, y: -11, width: 30, height: 22, rx: 7, class: "el-cuerpo" }, g);
      el("path", { d: "M-5,-6V1.5M5,-6V1.5", class: "el-glifo grueso" }, g);
      if (p.tierra === "si") el("circle", { cy: 6.5, r: 2.4, class: "el-glifo-f" }, g);
    } else if (p.tipo === "tecla") {
      const n = Math.max(1, (p.modulos || []).length), e = p.enchufes || 0;
      const wt = 9 + 7 * n, w = wt + (e ? 2 + 15 * e : 0);
      el("rect", { x: -w / 2, y: -14, width: w, height: 28, rx: 3, class: "el-cuerpo" }, g);
      for (let i = 0; i < n; i++) { const x = -w / 2 + 8 + 7 * i; el("line", { x1: x, y1: -7, x2: x, y2: 7, class: "el-glifo grueso" }, g); }
      if (e) { // enchufe en la misma placa: una división y las dos patitas
        const x0 = -w / 2 + wt;
        el("line", { x1: x0, y1: -14, x2: x0, y2: 14, class: "el-glifo" }, g);
        for (let j = 0; j < e; j++) {
          const cx = x0 + 8.5 + 15 * j;
          el("path", { d: `M${cx - 3.5},-6V1M${cx + 3.5},-6V1`, class: "el-glifo grueso" }, g);
          if (p.tierra === "si") el("circle", { cx, cy: 6.5, r: 2.2, class: "el-glifo-f" }, g);
        }
      }
      return w / 2;
    } else {
      const [k, , sigla] = subtipo(p.subtipo);
      const w = Math.max(28, sigla.length * 11 + 10);
      el("rect", { x: -w / 2, y: -13, width: w, height: 26, rx: k === "tablero" ? 2 : 6, class: "el-cuerpo" }, g);
      el("text", { class: "el-sigla" }, g, sigla);
      return w / 2;
    }
    return 14;
  }

  function dibujarElectrica(g, nivel) {
    if (!S.elec) return;
    const E = S.elec, m = S.ed.modo;
    const sel = S.sel?.tipo === "elec" ? ePunto(S.sel.id) : null;
    const foco = m?.tipo === "vincular" ? ePunto(m.tecla) : sel;
    const rel = new Set();
    const gl = el("g", { class: "el-links" }, g);
    for (const t of E.puntos.filter((p) => p.tipo === "tecla")) {
      (t.modulos || []).forEach((mod, i) => {
        for (const id of mod.controla || []) {
          const o = ePunto(id);
          if (!o) continue;
          const on = !!foco && (foco.id === t.id || foco.id === o.id) && (m?.tipo !== "vincular" || i === m.punto);
          if (on) { rel.add(t.id); rel.add(o.id); }
          if (t.nivel !== nivel || o.nivel !== nivel) continue;
          const [x1, y1] = t.pos, [x2, y2] = o.pos, k = 0.18;
          const cx = (x1 + x2) / 2 - (y2 - y1) * k, cy = (y1 + y2) / 2 + (x2 - x1) * k;
          el("path", { d: `M${x1},${y1} Q${cx},${cy} ${x2},${y2}`, class: `el-link${on ? " on" : ""}` }, gl);
        }
      });
    }
    if (foco) rel.delete(foco.id);
    const circ = m?.tipo === "circuito" ? m.id : null;
    for (const p of E.puntos.filter((p) => p.nivel === nivel)) {
      const c = circuitoDe(p), color = eCirc(c)?.color;
      const cls = ["el-p", `el-${p.tipo}`, color ? "con-color" : "", c && !p.circuito ? "inferido" : "",
        foco?.id === p.id ? "sel" : "", rel.has(p.id) ? "rel" : "", p.funciona === false ? "falla" : "",
        circ ? (p.circuito === circ ? "en-circ" : p.circuito ? "otro-circ" : "") : ""].join(" ").replace(/\s+/g, " ");
      const n = el("g", { class: cls, "data-elec": p.id, transform: `translate(${p.pos[0]},${p.pos[1]})`, style: color ? `--c:${color}` : null }, g);
      el("circle", { r: 26, class: "el-hit" }, n);
      el("circle", { r: 22, class: "el-halo" }, n);
      const mitad = simbolo(n, p);
      el("text", { x: Math.max(17, mitad + 2), y: -15, class: "el-id" }, n, p.id + (p.tipo === "enchufe" && p.bocas > 1 ? ` ×${p.bocas}` : ""));
      el("title", {}, n, `${p.id} · ${tipoNombre(p)}${p.nombre ? " · " + p.nombre : ""}`);
    }
  }

  /** Clicks sobre el plano con la capa eléctrica prendida. Devuelve true si los atendió. */
  function clickElectrica(e, pt) {
    if (!S.elec || !S.capas.electrica || S.nivel === "techos") return false;
    const id = e.target.closest("[data-elec]")?.dataset.elec;
    const pos = [Math.round(pt.x), Math.round(pt.y)];
    const m = S.ed.modo;
    if (bloqueado()) {
      if (!id) return false;
      S.sel = { tipo: "elec", id };
      S.ed.panel = null;
    } else if (m?.tipo === "mover") {
      const p = ePunto(m.id);
      if (p && !id) cambiar(() => { p.pos = pos; p.nivel = S.nivel; p.ambiente = lugarEn(S.nivel, pos); });
      S.ed.modo = null;
      S.sel = { tipo: "elec", id: m.id };
    } else if (m?.tipo === "vincular") {
      const t = ePunto(m.tecla), mod = t?.modulos?.[m.punto];
      if (!mod) S.ed.modo = null;
      else if (id && id !== t.id) {
        if (ePunto(id).tipo === "tecla") avisar("Una tecla no prende otra tecla: tocá la luz o el enchufe que se prendió.");
        else cambiar(() => { const i = mod.controla.indexOf(id); if (i >= 0) mod.controla.splice(i, 1); else mod.controla.push(id); });
      } else if (!id) {
        cambiar(() => { mod.controla.push(crearPunto("luz", pos).id); });
      }
    } else if (m?.tipo === "circuito") {
      if (id) { const p = ePunto(id); cambiar(() => { p.circuito = p.circuito === m.id ? null : m.id; }); }
    } else if (S.ed.herramienta) {
      if (id) S.sel = { tipo: "elec", id };
      else { let p; cambiar(() => { p = crearPunto(S.ed.herramienta, pos); }); S.sel = { tipo: "elec", id: p.id }; }
      S.ed.panel = null;
    } else if (id) {
      S.sel = { tipo: "elec", id };
      S.ed.panel = null;
    } else return false;
    refrescarElec();
    return true;
  }

  function irAPunto(id, desdePanel) {
    const p = ePunto(id);
    if (!p) return;
    S.sel = { tipo: "elec", id };
    S.ed.panel = null;
    if (S.ed.modo?.tipo !== "circuito") S.ed.modo = null;
    if (S.nivel !== p.nivel) { S.nivel = p.nivel; store.set("nivel", S.nivel); history.replaceState(null, "", `#plano/${S.nivel}`); renderNiveles(); }
    const rect = $("#plano").getBoundingClientRect();
    const ratio = rect.height / rect.width || 1;
    const vw = Math.min(S.view.w, 700), vh = vw * ratio;
    S.view = { x: p.pos[0] - vw / 2, y: p.pos[1] - vh * 0.3, w: vw, h: vh };
    refrescarElec();
    if (desdePanel && (rect.top < 0 || rect.bottom > innerHeight)) $(".canvas-wrap").scrollIntoView({ block: "start", behavior: "smooth" });
  }

  /** Pregunta con un diálogo propio (dentro del chat de Claude no hay confirm). */
  function preguntar(msg, si) {
    let d = $("#el-dialogo");
    if (!d) {
      d = document.createElement("dialog");
      d.id = "el-dialogo";
      d.className = "el-dialogo";
      d.innerHTML = `<form method="dialog"><p></p><div class="rev-acciones"><button class="btn" value="no">Cancelar</button><button class="btn peligro" value="si"></button></div></form>`;
      document.body.appendChild(d);
    }
    if (!d.showModal) return Promise.resolve(window.confirm(msg));
    d.querySelector("p").textContent = msg;
    d.querySelector('[value="si"]').textContent = si;
    d.returnValue = "";
    return new Promise((res) => {
      d.addEventListener("close", () => res(d.returnValue === "si"), { once: true });
      d.showModal();
      d.querySelector('[value="no"]').focus();
    });
  }

  function avisar(msg) {
    S.ed.aviso = msg;
    renderBanner();
    clearTimeout(S.ed.timerAviso);
    S.ed.timerAviso = setTimeout(() => { S.ed.aviso = null; renderBanner(); }, 4000);
  }

  function refrescarElec() {
    renderPlano(false);
    renderDetalle();
    renderLeyenda();
    renderElecUI();
  }

  // --- interfaz sobre el plano (barra, aviso, ficha) ---
  /** Re-renderiza sin perder qué <details> estaban abiertos ni el scroll. */
  function conservar(box, html) {
    const abiertos = new Set([...box.querySelectorAll("details[data-k]")].filter((d) => d.open).map((d) => d.dataset.k));
    const top = box.scrollTop;
    box.innerHTML = html;
    box.querySelectorAll("details[data-k]").forEach((d) => { if (abiertos.has(d.dataset.k)) d.open = true; });
    box.scrollTop = top;
  }
  const segHTML = (attr, ops, val) => `<div class="el-seg" role="group">${ops.map(([v, t]) =>
    `<button type="button" ${attr} data-v='${JSON.stringify(v)}' aria-pressed="${v === val || (v === null && val == null)}">${esc(t)}</button>`).join("")}</div>`;
  const campo = (titulo, html) => `<div class="el-campo"><span class="el-k">${titulo}</span>${html}</div>`;
  /** Botones de la cabecera de la ficha: achicar (para seguir tocando el plano) y cerrar. */
  const botonesCab = () => `<button type="button" class="el-x" data-el-acc="min" aria-label="${S.ed.hojaMin ? "Agrandar" : "Achicar"} la ficha" title="${S.ed.hojaMin ? "Agrandar" : "Achicar"} la ficha">${S.ed.hojaMin ? "▴" : "▾"}</button>
      <button type="button" class="el-x" data-el-acc="cerrar" aria-label="Cerrar la ficha">×</button>`;

  /** Mientras conecta con lo guardado, o si es solo para mirar, no se edita. */
  const bloqueado = () => S.ed.soloLectura || (S.ed.nube && !S.ed.listo);

  function renderElecUI() {
    if (!S.elec) return;
    const on = !!S.capas.electrica && S.nivel !== "techos";
    $("#el-ui").hidden = !on;
    $(".canvas-wrap").classList.toggle("con-el", on);
    $("#plano").classList.toggle("poniendo", on && !!(S.ed.herramienta || S.ed.modo));
    renderPanelElec();
    if (!on) return;
    $("#el-barra").hidden = S.ed.soloLectura;
    if (S.ed.soloLectura) { renderBanner(); renderHoja(); return; }
    const off = bloqueado() ? "disabled" : "";
    $("#el-barra").innerHTML = ["luz", "enchufe", "tecla", "otro"].map((k) =>
      `<button type="button" data-el-herr="${k}" aria-pressed="${S.ed.herramienta === k}" ${off}>${ICONOS[k]}<span>${EL_TIPOS[k].nombre}</span></button>`).join("")
      + `<button type="button" data-el-acc="circuitos" aria-pressed="${S.ed.panel === "circuitos"}" ${off}>${ICONOS.circuito}<span>Circuitos</span></button>`
      + `<button type="button" data-el-acc="deshacer" ${S.ed.deshacer.length && !off ? "" : "disabled"}>${ICONOS.deshacer}<span>Deshacer</span></button>`;
    renderBanner();
    renderHoja();
  }

  function renderBanner() {
    const b = $("#el-banner");
    if (!b) return;
    const m = S.ed.modo, listo = `<button type="button" class="btn primario" data-el-acc="listo">Listo</button>`;
    let h = "";
    if (S.ed.soloLectura) h = S.ed.motivo ? `<span>${esc(S.ed.motivo)}</span>` : "";
    else if (S.ed.nube && !S.ed.listo) h = `<span>${S.ed.estado === "lento" ? "Tarda en conectar con lo guardado. Esperá un poco más: no hace falta recargar." : "Conectando con lo guardado…"}</span>`;
    else if (S.ed.estado === "error") h = `<span>⚠ No se pudo guardar (${esc(S.ed.error)}). Los cambios siguen en esta pantalla.</span><button type="button" class="btn" data-el-acc="reintentar">Reintentar</button>`;
    else if (S.ed.aviso) h = `<span>${esc(S.ed.aviso)}</span>`;
    else if (m?.tipo === "vincular") h = `<span>Prendé el <b>punto ${m.punto + 1}</b> de <b>${esc(m.tecla)}</b> y tocá lo que se prendió. Si es una luz que no está en el plano, tocá donde está y se agrega.</span>${listo}`;
    else if (m?.tipo === "circuito") { const c = eCirc(m.id); h = `<span>Con la térmica <b>${esc(m.id)}${c?.nombre ? " · " + esc(c.nombre) : ""}</b> bajada, tocá todo lo que se apagó. Tocá de nuevo para sacarlo.</span>${listo}`; }
    else if (m?.tipo === "mover") h = `<span>Tocá el lugar nuevo de <b>${esc(m.id)}</b>.</span><button type="button" class="btn" data-el-acc="listo">Cancelar</button>`;
    else if (S.ed.herramienta) h = `<span>Tocá el plano en ${EL_TIPOS[S.ed.herramienta].cada}. Para terminar, tocá el botón de nuevo.</span>`;
    b.hidden = !h;
    b.innerHTML = h;
  }

  function hojaPunto(p) {
    const color = eCirc(circuitoDe(p))?.color;
    const set = (k) => `data-el-set="${k}"`;
    let h = `<div class="el-cab"><span class="el-chip" ${color ? `style="--c:${color}"` : ""}>${esc(p.id)}</span>
      <div><strong>${esc(tipoNombre(p))}</strong> <span class="muted">· ${esc(lugarNombre(p.ambiente))} · ${esc(nivelCorto(p.nivel))}</span>
      ${S.ed.hojaMin ? `<br><span class="muted el-resumen">${esc(describirPunto(p))}</span>` : ""}</div>
      ${botonesCab()}</div>`;
    if (S.ed.hojaMin) return h;
    if (p.tipo === "luz") h += campo("Tipo", segHTML(set("montaje"), MONTAJES, p.montaje));
    if (p.tipo === "enchufe") {
      h += campo("Bocas", segHTML(set("bocas"), [[1, "1"], [2, "2"], [3, "3"], [4, "4"]], p.bocas));
      h += campo("Tierra", segHTML(set("tierra"), SI_NO_SE, p.tierra));
      h += campo("Altura", segHTML(set("altura"), ALTURAS, p.altura));
    }
    if (p.tipo === "otro") h += campo("Qué es", `<select ${set("subtipo")}>${SUBTIPOS.map(([k, t]) => `<option value="${k}" ${k === p.subtipo ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`);
    if (p.tipo === "tecla") {
      const vm = S.ed.modo?.tipo === "vincular" && S.ed.modo.tecla === p.id ? S.ed.modo.punto : -1;
      h += `<div class="el-mods">${p.modulos.map((m, i) => `<div class="el-mod${vm === i ? " on" : ""}">
          <span class="el-k">Punto ${i + 1}</span>
          <span class="el-prende">${m.controla.length ? m.controla.map((id) => `<button type="button" class="el-ref" data-el-ir="${esc(id)}">${esc(id)}</button>`).join("") : `<span class="muted">no prende nada todavía</span>`}</span>
          <button type="button" class="btn${vm === i ? " primario" : ""}" data-el-acc="vincular" data-i="${i}">${vm === i ? "Listo" : "Vincular"}</button>
          ${p.modulos.length > 1 ? `<button type="button" class="el-x" data-el-acc="quitar-mod" data-i="${i}" aria-label="Quitar el punto ${i + 1}">×</button>` : ""}
        </div>`).join("")}
        <button type="button" class="btn" data-el-acc="agregar-mod">+ Otro punto en la misma placa</button></div>`;
      h += campo("Enchufe en la placa", segHTML(set("enchufes"), [[0, "No"], [1, "1"], [2, "2"]], p.enchufes || 0));
      if (p.enchufes) h += campo("Tierra del enchufe", segHTML(set("tierra"), SI_NO_SE, p.tierra));
    } else {
      const ts = teclasDe(p.id);
      h += campo("Se prende con", ts.length ? `<span class="el-prende">${ts.map((x) => `<button type="button" class="el-ref" data-el-ir="${esc(x.t.id)}">${esc(refTecla(x))}</button>`).join("")}</span>`
        : `<span class="muted">${p.tipo === "luz" ? "ninguna tecla vinculada" : "directo, sin tecla"}</span>`);
    }
    h += campo("Funciona", segHTML(set("funciona"), SI_NO, p.funciona));
    h += campo("Circuito", `<select ${set("circuito")}><option value="">${p.tipo === "tecla" && circuitoDe(p) ? `El de lo que prende (${esc(circuitoDe(p))})` : "Sin identificar"}</option>${S.elec.circuitos.map((c) =>
      `<option value="${esc(c.id)}" ${c.id === p.circuito ? "selected" : ""}>${esc(c.id)}${c.nombre ? " · " + esc(c.nombre) : ""}</option>`).join("")}</select>`);
    h += campo("Nombre", `<input type="text" ${set("nombre")} value="${esc(p.nombre || "")}" placeholder="${PLACEHOLDER[p.tipo] || ""}">`);
    h += campo("Nota", `<textarea ${set("nota")} rows="2" placeholder="Ej.: chispea, está flojo, calienta, cable de tela…">${esc(p.nota || "")}</textarea>`);
    h += `<div class="el-acciones"><button type="button" class="btn" data-el-acc="mover">Mover</button><button type="button" class="btn peligro" data-el-acc="borrar">Borrar</button></div>`;
    return h;
  }

  /** Ficha de solo lectura: qué es, dónde está y todo lo cargado en una línea. */
  function hojaLectura(p) {
    const color = eCirc(circuitoDe(p))?.color;
    return `<div class="el-cab"><span class="el-chip" ${color ? `style="--c:${color}"` : ""}>${esc(p.id)}</span>
      <div><strong>${esc(tipoNombre(p))}</strong> <span class="muted">· ${esc(lugarNombre(p.ambiente))} · ${esc(nivelCorto(p.nivel))}</span>
      <br><span class="muted">${esc(describirPunto(p))}</span></div>
      <button type="button" class="el-x" data-el-acc="cerrar" aria-label="Cerrar">×</button></div>`;
  }

  function hojaCircuitos() {
    const C = S.elec.circuitos, P = S.elec.puntos;
    const marcando = S.ed.modo?.tipo === "circuito" ? S.ed.modo.id : null;
    const sinCirc = P.filter((p) => !circuitoDe(p) && p.tipo !== "tecla" && !(p.tipo === "otro" && SIN_CONSUMO.includes(p.subtipo))).length;
    let h = `<div class="el-cab"><span class="el-chip">${ICONOS.circuito}</span>
      <div><strong>Circuitos del tablero</strong><br><span class="muted">${C.length} ${C.length === 1 ? "cargado" : "cargados"} · ${sinCirc} ${sinCirc === 1 ? "punto" : "puntos"} sin identificar</span></div>
      ${botonesCab()}</div>
      <p class="el-ayuda">Una fila por cada térmica. Bajá <b>una sola</b>, tocá <b>Marcar</b> y tocá en el plano todo lo que se apagó (dejá las luces prendidas antes; los enchufes, con un cargador o un buscapolo).</p>`;
    h += `<ul class="el-circs">${C.map((c) => {
      const n = P.filter((p) => p.circuito === c.id).length, on = marcando === c.id;
      const cs = (k) => `data-circ-set="${k}" data-id="${esc(c.id)}"`;
      return `<li class="${on ? "on" : ""}" style="--c:${c.color}">
        <div class="el-circ-fila"><span class="el-dot"></span><strong>${esc(c.id)}</strong>
          <input type="text" data-circ="${esc(c.id)}" data-campo="nombre" value="${esc(c.nombre || "")}" placeholder="Rótulo (ej.: luces PB)" aria-label="Rótulo de ${esc(c.id)}">
          <span class="muted el-n" title="Puntos marcados">${n}</span>
          <button type="button" class="btn${on ? " primario" : ""}" data-el-acc="marcar-circ" data-id="${esc(c.id)}">${on ? "Listo" : "Marcar"}</button></div>
        <details data-k="circ-${esc(c.id)}"><summary>Más datos</summary>
          ${campo("Protección", `<input type="text" data-circ="${esc(c.id)}" data-campo="proteccion" value="${esc(c.proteccion || "")}" placeholder="Ej.: térmica 2 × 16 A">`)}
          ${campo("Pasa por el disyuntor", segHTML(cs("diferencial"), [[true, "Sí"], [false, "No"], [null, "No sé"]], c.diferencial))}
          ${campo("Nota", `<input type="text" data-circ="${esc(c.id)}" data-campo="nota" value="${esc(c.nota || "")}" placeholder="Ej.: también corta el portón">`)}
          <button type="button" class="btn peligro" data-el-acc="borrar-circ" data-id="${esc(c.id)}">Borrar ${esc(c.id)}</button>
        </details></li>`;
    }).join("")}</ul>
      <button type="button" class="btn" data-el-acc="agregar-circ">+ Agregar circuito (una térmica)</button>`;
    return S.ed.hojaMin ? h.slice(0, h.indexOf('<p class="el-ayuda">')) : h;
  }

  function renderHoja() {
    const box = $("#el-hoja");
    const vinc = S.ed.modo?.tipo === "vincular" ? ePunto(S.ed.modo.tecla) : null;
    const p = vinc || (S.sel?.tipo === "elec" ? ePunto(S.sel.id) : null);
    const html = p ? (bloqueado() ? hojaLectura(p) : hojaPunto(p)) : S.ed.panel === "circuitos" && !bloqueado() ? hojaCircuitos() : "";
    box.hidden = !html;
    conservar(box, html);
  }

  // --- panel lateral: progreso, datos generales, resumen, exportar ---
  function describirPunto(p) {
    const partes = [];
    if (p.nombre) partes.push(p.nombre);
    if (p.tipo === "luz") {
      partes.push(MONTAJES.find((m) => m[0] === p.montaje)?.[1] || "Luz");
      const ts = teclasDe(p.id);
      partes.push(ts.length ? "prende con " + ts.map(refTecla).join(" y ") : "sin tecla");
    } else if (p.tipo === "enchufe") {
      partes.push(`${p.bocas || 1} ${p.bocas > 1 ? "bocas" : "boca"}`);
      if (p.tierra) partes.push(p.tierra === "si" ? "con tierra" : "sin tierra");
      if (p.altura) partes.push(ALTURAS.find((a) => a[0] === p.altura)?.[1].toLowerCase());
      const ts = teclasDe(p.id);
      if (ts.length) partes.push("comandado por " + ts.map(refTecla).join(" y "));
    } else if (p.tipo === "tecla") {
      partes.push(p.modulos.map((m, i) => `${p.modulos.length > 1 ? `${i + 1}` : "prende"} → ${m.controla.join(", ") || "?"}`).join(" · "));
      if (p.enchufes) partes.push(`con ${p.enchufes > 1 ? p.enchufes + " enchufes" : "enchufe"} en la placa${p.tierra === "si" ? " (con tierra)" : p.tierra === "no" ? " (sin tierra)" : ""}`);
    } else partes.push(subtipo(p.subtipo)[1]);
    const c = circuitoDe(p);
    if (c) partes.push(c);
    if (p.funciona === false) partes.push("no funciona");
    if (p.nota) partes.push(p.nota);
    return partes.join(" · ");
  }

  function renderEstadoElec() {
    const box = $("#el-estado");
    if (!box) return;
    const e = S.ed.estado;
    box.className = `el-estado ${e || ""}`;
    box.textContent = S.ed.soloLectura
      ? (S.elec.actualizado ? `Actualizado el ${S.elec.actualizado.slice(0, 10).split("-").reverse().join("/")} a las ${S.elec.actualizado.slice(11, 16)}` : "Todavía no hay nada cargado")
      : S.ed.nube
      ? { conectando: "Conectando…", lento: "Conectando… (tarda más de lo normal)", ok: "✓ Guardado en la página", guardando: "Guardando…", error: "⚠ No se pudo guardar" }[e] || ""
      : S.ed.api
      ? { ok: "✓ Guardado en data/electrica.json", guardando: "Guardando…", error: "⚠ No se pudo guardar" }[e] || ""
      : S.ed.borrador ? "Borrador en este dispositivo, sin publicar" : "Sin cambios";
  }

  function renderPanelElec() {
    const box = $("#el-panel");
    box.hidden = !S.capas.electrica || !S.elec;
    if (box.hidden) return;
    const E = S.elec, P = E.puntos, G = E.general || {};
    const enTeclas = P.reduce((a, p) => a + (p.tipo === "tecla" && p.enchufes || 0), 0);
    const cuenta = (t) => P.filter((p) => p.tipo === t).length + (t === "enchufe" ? enTeclas : 0);
    const faltan = [
      [P.filter((p) => p.tipo === "luz" && !teclasDe(p.id).length).length, "luces sin tecla vinculada", "luz sin tecla vinculada"],
      [P.filter((p) => p.tipo === "tecla" && p.modulos.some((m) => !m.controla.length)).length, "teclas con algún punto sin vincular", "tecla con algún punto sin vincular"],
      [P.filter((p) => !circuitoDe(p) && p.tipo !== "tecla" && !(p.tipo === "otro" && SIN_CONSUMO.includes(p.subtipo))).length, "puntos sin circuito", "punto sin circuito"],
      [P.filter((p) => p.tipo === "enchufe" && p.funciona == null).length, "enchufes sin probar", "enchufe sin probar"],
    ].filter(([n]) => n);
    const fallas = P.filter((p) => p.funciona === false);
    const gen = (k) => `data-gen="${k}"`;
    // agrupado por ambiente, en el orden de la casa
    const orden = [...S.casa.ambientes.map((a) => a.id), ...S.casa.zonas.map((z) => z.id)];
    const grupos = [...new Set(P.map((p) => p.ambiente ?? null))].sort((a, b) => (orden.indexOf(a) + 1 || 999) - (orden.indexOf(b) + 1 || 999));
    const item = (p) => `<li><button type="button" class="el-ref" data-el-ir="${esc(p.id)}">${esc(p.id)}</button> ${esc(describirPunto(p))}</li>`;
    const ordenTipo = (a, b) => Object.keys(EL_TIPOS).indexOf(a.tipo) - Object.keys(EL_TIPOS).indexOf(b.tipo) || a.id.localeCompare(b.id, "es", { numeric: true });
    let h = `<h2 class="label">Relevamiento eléctrico</h2><p id="el-estado"></p>
      <p class="el-stats">${Object.keys(EL_TIPOS).map((t) => `<span><b>${cuenta(t)}</b> ${cuenta(t) === 1 ? EL_TIPOS[t].uno : EL_TIPOS[t].varios}${t === "enchufe" && enTeclas ? ` <span class="muted">(${enTeclas} en teclas)</span>` : ""}</span>`).join("")}<span><b>${E.circuitos.length}</b> ${E.circuitos.length === 1 ? "circuito" : "circuitos"}</span></p>`;
    if (P.length && (faltan.length || fallas.length)) {
      h += `<ul class="el-faltan">${faltan.map(([n, pl, sg]) => `<li>${n} ${n === 1 ? sg : pl}</li>`).join("")}
        ${fallas.length ? `<li class="mal">No funcionan: ${fallas.map((p) => `<button type="button" class="el-ref" data-el-ir="${esc(p.id)}">${esc(p.id)}</button>`).join(" ")}</li>` : ""}</ul>`;
    }
    const L = bloqueado();
    if (L) {
      const nombres = { monofasico: "monofásico", trifasico: "trifásico", si: "sí", no: "no" };
      const datos = [["Suministro", G.suministro], ["Disyuntor", G.disyuntor], ["Puesta a tierra", G.puesta_a_tierra], ["Potencia contratada", G.potencia_contratada], ["Nota", G.nota]].filter(([, v]) => v);
      h += `<p class="el-ayuda">${S.ed.nube && !S.ed.soloLectura ? "Conectando con lo guardado. En un ratito se puede editar."
        : `${S.ed.motivo ? esc(S.ed.motivo) + " " : "Vista para ir viendo lo que me contás. "}Para agregar o corregir algo, decímelo en el chat.`}${P.length ? " Tocá un punto para ver qué es y qué lo prende." : ""}</p>
        ${datos.length ? `<dl class="kv">${datos.map(([k, v]) => `<dt>${k}</dt><dd>${esc(nombres[v] || v)}</dd>`).join("")}</dl>` : ""}`;
    }
    if (!L) h += `<details data-k="guia" ${P.length ? "" : "open"}><summary>Cómo relevar, paso a paso</summary><ol class="el-guia">
        <li><b>Tablero.</b> Sacale una foto. Tocá <b>Circuitos</b> y cargá una fila por cada térmica, con el rótulo que tenga. Poné el tablero en el plano con <b>Otro</b>.</li>
        <li><b>Ambiente por ambiente.</b> Elegí <b>Luz</b>, <b>Enchufe</b> o <b>Tecla</b> y tocá el plano donde está cada uno. Incluí el frente, el patio y la galería. Conviene apagar la capa de desagües.</li>
        <li><b>Qué prende cada tecla.</b> Tocá la tecla, <b>Vincular</b>, prendé ese punto y tocá la luz que se prendió. Si una luz se prende desde dos lugares (escalera), vinculala desde las dos teclas. Si la placa también tiene un enchufe, marcalo en la ficha de la tecla.</li>
        <li><b>Circuitos.</b> Prendé todas las luces, bajá <b>una</b> térmica, tocá <b>Marcar</b> y tocá todo lo que se apagó. Los enchufes, con un cargador de celular o un buscapolo. Subila y seguí con la próxima.</li>
        <li><b>Enchufes.</b> Con un probador de enchufes marcá si tienen tierra y si funcionan.</li>
        <li><b>Problemas.</b> En la nota: chispea, calienta, está flojo, sin tapa, cable de tela. Si no anda, marcá <b>Funciona: No</b>.</li>
      </ol><p class="el-ayuda">No hace falta abrir cajas ni tocar cables: alcanza con mirar, prender y apagar. Si algo calienta o huele a quemado, bajá esa térmica y anotalo.</p></details>
      <details data-k="general"><summary>Suministro y tablero</summary>
        ${campo("Suministro", segHTML(gen("suministro"), [["monofasico", "Monofásico"], ["trifasico", "Trifásico"], [null, "No sé"]], G.suministro))}
        ${campo("Disyuntor", segHTML(gen("disyuntor"), SI_NO_SE, G.disyuntor))}
        ${campo("Puesta a tierra", segHTML(gen("puesta_a_tierra"), SI_NO_SE, G.puesta_a_tierra))}
        ${campo("Potencia contratada", `<input type="text" ${gen("potencia_contratada")} value="${esc(G.potencia_contratada || "")}" placeholder="Ej.: 6 kW (está en la factura)">`)}
        ${campo("Nota", `<textarea ${gen("nota")} rows="2" placeholder="Ej.: tablero viejo, con fusibles; la jabalina está en el patio">${esc(G.nota || "")}</textarea>`)}
      </details>`;
    if (P.length) {
      h += `<details data-k="ambientes" ${L ? "open" : ""}><summary>Por ambiente</summary>${grupos.map((a) => {
        const lista = P.filter((p) => (p.ambiente ?? null) === a).sort(ordenTipo);
        const niveles = [...new Set(lista.map((p) => nivelCorto(p.nivel)))].join(", ");
        return `<p class="t-grupo">${esc(lugarNombre(a))} <span class="muted" style="text-transform:none;letter-spacing:0;font-weight:400">· ${esc(niveles)} · ${resumenTipos(lista)}</span></p><ul class="el-lista">${lista.map(item).join("")}</ul>`;
      }).join("")}</details>`;
    }
    if ((E.pendiente_relevar || []).length) h += `<details data-k="pendiente"><summary>Falta averiguar (${E.pendiente_relevar.length})</summary><ul class="mini">${E.pendiente_relevar.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>`;
    const base = S.ed.publicado?.actualizado;
    if (!L) h += `<div class="el-export">
      ${S.ed.nube ? `<p class="el-ayuda">Se guarda solo, en esta página: lo ves igual desde la compu o el celular, y yo lo leo desde el chat.</p>`
        : S.ed.api ? `<p class="el-ayuda">Cada cambio se guarda en <code>data/electrica.json</code>. Al terminar, hacé commit.</p>`
        : `<p class="el-ayuda">${S.ed.borrador ? "Lo que cargaste está guardado en este dispositivo. Al terminar, descargalo o compartilo y pasámelo para sumarlo a la casa." : "Lo que cargues se guarda en este dispositivo."}</p>
        ${S.ed.borrador && base && S.ed.baseBorrador !== base ? `<p class="aviso" style="margin:6px 0">El archivo publicado cambió (${esc(base.replace("T", " "))}) después de que empezaste este borrador. Pasame el borrador y los combino.</p>` : ""}`}
      <div class="rev-acciones">
        ${S.ed.nube ? "" : `<button type="button" class="btn" data-el-acc="descargar">Descargar</button>`}
        ${navigator.share && !S.ed.nube ? `<button type="button" class="btn" data-el-acc="compartir">Compartir</button>` : ""}
        <button type="button" class="btn" data-el-acc="copiar">Copiar</button>
        <button type="button" class="btn" data-el-acc="importar">Importar…</button>
        ${S.ed.borrador ? `<button type="button" class="btn peligro" data-el-acc="descartar">Descartar borrador</button>` : ""}
      </div></div>`;
    conservar(box, h);
    renderEstadoElec();
  }

  // --- exportar / importar ---
  const textoElectrica = () => JSON.stringify(S.elec, null, 2) + "\n";
  function descargarElectrica() {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([textoElectrica()], { type: "application/json" }));
    a.download = "electrica.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  async function compartirElectrica() {
    const f = new File([textoElectrica()], "electrica.json", { type: "application/json" });
    try {
      if (navigator.canShare?.({ files: [f] })) await navigator.share({ files: [f], title: "Relevamiento eléctrico" });
      else await navigator.share({ title: "Relevamiento eléctrico", text: textoElectrica() });
    } catch (err) { if (err.name !== "AbortError") descargarElectrica(); }
  }
  async function copiarElectrica() {
    const txt = textoElectrica();
    let ok = false;
    try { await navigator.clipboard.writeText(txt); ok = true; } catch {
      const ta = document.createElement("textarea");
      ta.value = txt; ta.style.cssText = "position:fixed;opacity:0";
      document.body.appendChild(ta); ta.select();
      try { ok = document.execCommand("copy"); } catch { /* sin portapapeles */ }
      ta.remove();
    }
    avisar(ok ? "Copiado: pegalo en el chat o en data/electrica.json." : "No se pudo copiar. Probá con Descargar.");
  }
  async function importarElectrica(file) {
    try {
      const d = JSON.parse(await file.text());
      if (!Array.isArray(d.puntos) || !Array.isArray(d.circuitos)) throw new Error("no parece un relevamiento eléctrico (faltan puntos o circuitos)");
      if (S.elec.puntos.length && !await preguntar(`¿Reemplazar lo cargado (${S.elec.puntos.length} puntos) por el archivo (${d.puntos.length} puntos)?`, "Reemplazar")) return;
      if (bloqueado()) return;
      cambiar(() => { S.elec = normalizarElec(d); });
      S.sel = null; S.ed.modo = null;
      refrescarElec();
      avisar(`Importado: ${d.puntos.length} puntos y ${d.circuitos.length} circuitos.`);
    } catch (err) { avisar("No se pudo importar: " + err.message); }
  }

  // --- eventos ---
  function setPunto(k, v, nodo) {
    const p = S.sel?.tipo === "elec" && ePunto(S.sel.id);
    if (!p) return;
    if (k === "circuito") v = v || null;
    const texto = k === "nombre" || k === "nota";
    if (texto) v = String(v).trim();
    if ((p[k] ?? (texto ? "" : k === "enchufes" ? 0 : null)) === v) return;
    cambiar(() => {
      if ((texto || k === "enchufes") && !v) { delete p[k]; if (k === "enchufes") delete p.tierra; } else p[k] = v;
    });
    if (k === "subtipo") S.ed.ultimoSubtipo = v;
    marcarSeg(nodo);
    renderPlano(false); renderDetalle(); renderLeyenda(); renderPanelElec();
    if (k === "circuito" || k === "subtipo" || k === "enchufes") renderHoja();
  }
  function setCircuito(id, k, v, nodo) {
    const c = eCirc(id);
    if (!c) return;
    if (typeof v === "string") v = v.trim();
    if ((c[k] ?? null) === v) return;
    cambiar(() => { c[k] = v; });
    marcarSeg(nodo);
    renderLeyenda(); renderPanelElec(); renderBanner();
  }
  function setGeneral(k, v, nodo) {
    const G = S.elec.general;
    if (typeof v === "string") v = v.trim() || null;
    if ((G[k] ?? null) === v) return;
    cambiar(() => { G[k] = v; });
    marcarSeg(nodo);
  }
  function marcarSeg(nodo) {
    if (nodo?.matches?.(".el-seg button")) nodo.parentElement.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === nodo)));
  }

  function accionElec(b) {
    const acc = b.dataset.elAcc, p = S.sel?.tipo === "elec" ? ePunto(S.sel.id) : null, i = +b.dataset.i;
    const m = S.ed.modo;
    switch (acc) {
      case "cerrar": S.sel = null; S.ed.panel = null; S.ed.modo = null; break;
      case "min": S.ed.hojaMin = !S.ed.hojaMin; store.set("hoja-min", S.ed.hojaMin); renderHoja(); return;
      case "listo": S.ed.modo = null; break;
      case "deshacer": deshacer(); return;
      case "circuitos":
        S.ed.panel = S.ed.panel === "circuitos" ? null : "circuitos";
        S.ed.herramienta = null;
        if (S.sel?.tipo === "elec") S.sel = null;
        if (m && m.tipo !== "circuito" || !S.ed.panel) S.ed.modo = null;
        break;
      case "vincular":
        S.ed.modo = m?.tipo === "vincular" && m.punto === i && m.tecla === p?.id ? null : { tipo: "vincular", tecla: p.id, punto: i };
        S.ed.herramienta = null;
        break;
      case "agregar-mod": cambiar(() => p.modulos.push({ controla: [] })); break;
      case "quitar-mod":
        cambiar(() => p.modulos.splice(i, 1));
        if (m?.tipo === "vincular") S.ed.modo = null;
        break;
      case "mover": S.ed.modo = { tipo: "mover", id: p.id }; S.ed.herramienta = null; break;
      case "borrar": borrarPunto(p.id); break;
      case "agregar-circ": {
        const c = agregarCircuito();
        refrescarElec();
        $(`#el-hoja [data-circ="${c.id}"][data-campo="nombre"]`)?.focus();
        return;
      }
      case "marcar-circ":
        S.ed.modo = m?.tipo === "circuito" && m.id === b.dataset.id ? null : { tipo: "circuito", id: b.dataset.id };
        S.ed.herramienta = null; S.sel = null;
        break;
      case "borrar-circ": borrarCircuito(b.dataset.id); return;
      case "reintentar": guardarElec(); renderEstadoElec(); renderBanner(); return;
      case "descargar": descargarElectrica(); return;
      case "compartir": compartirElectrica(); return;
      case "copiar": copiarElectrica(); return;
      case "importar": $("#el-archivo").click(); return;
      case "descartar":
        preguntar("¿Descartar todo lo cargado en este dispositivo y volver a lo publicado?", "Descartar").then((ok) => {
          if (!ok) return;
          store.del("electrica-borrador");
          S.elec = structuredClone(S.ed.publicado);
          Object.assign(S.ed, { borrador: false, deshacer: [], modo: null, estado: "" });
          S.sel = null;
          refrescarElec();
        });
        return;
      default: return;
    }
    refrescarElec();
  }

  function armarElectrica() {
    S.ed.hojaMin = store.get("hoja-min", false);
    const clicks = (e) => {
      const b = e.target.closest("button");
      if (!b || b.disabled) return;
      if (b.dataset.elHerr) {
        const k = b.dataset.elHerr;
        S.ed.herramienta = S.ed.herramienta === k ? null : k;
        S.ed.modo = null;
        if (S.ed.herramienta) S.ed.panel = null;
        refrescarElec();
      } else if (b.dataset.elIr) irAPunto(b.dataset.elIr, e.currentTarget.id === "el-panel");
      else if (b.dataset.elSet) setPunto(b.dataset.elSet, JSON.parse(b.dataset.v), b);
      else if (b.dataset.circSet) setCircuito(b.dataset.id, b.dataset.circSet, JSON.parse(b.dataset.v), b);
      else if (b.dataset.gen) setGeneral(b.dataset.gen, JSON.parse(b.dataset.v), b);
      else if (b.dataset.elAcc) accionElec(b);
    };
    const cambios = (e) => {
      const t = e.target;
      if (t.dataset.elSet) setPunto(t.dataset.elSet, t.value, t);
      else if (t.dataset.circ) setCircuito(t.dataset.circ, t.dataset.campo, t.value, t);
      else if (t.dataset.gen) setGeneral(t.dataset.gen, t.value, t);
    };
    for (const box of [$("#el-ui"), $("#el-panel")]) {
      box.addEventListener("click", clicks);
      box.addEventListener("change", cambios);
      // lo que llegó de otro dispositivo mientras se escribía se muestra al salir del campo
      box.addEventListener("focusout", () => setTimeout(() => {
        if (S.ed.renderPendiente && !campoActivo()) { S.ed.renderPendiente = false; renderElecUI(); }
      }, 0));
    }
    $("#el-archivo").addEventListener("change", (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) importarElectrica(f); });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape" || !S.capas.electrica || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      if (S.ed.modo || S.ed.herramienta) { S.ed.modo = null; S.ed.herramienta = null; }
      else if (S.sel?.tipo === "elec" || S.ed.panel) { S.sel = null; S.ed.panel = null; }
      else return;
      refrescarElec();
    });
    // avisar antes de cerrar si hay un guardado pendiente en el servidor
    window.addEventListener("beforeunload", (e) => { if ((S.ed.api || S.ed.nube) && S.ed.estado === "guardando") e.preventDefault(); });
  }

  // ---------- fases ----------
  function colorFase(f) { return `var(--f-${f.tipo === "futura" ? "futura" : f.color})`; }
  function renderFases(sub) {
    const F = S.fases.fases;
    if (sub && F.some((f) => f.id === sub)) S.fase = sub;
    const sel = F.find((f) => f.id === S.fase) || F[F.length - 1];
    $("#timeline").innerHTML = F.map((f) => `
      <li><button type="button" data-fase="${f.id}" aria-pressed="${f.id === sel.id}" style="--c:${f.tipo === "actual" ? "var(--ink)" : colorFase(f)}">
        <span class="t-fecha">${esc(f.fecha || "fecha sin datos")}</span>
        <span class="t-nombre">${esc(f.nombre)}</span>
        <span class="t-m2">${fmtM(f.total_m2)} m²</span>
      </button></li>`).join("");
    $("#timeline").onclick = (e) => {
      const b = e.target.closest("[data-fase]");
      if (b) location.hash = `#fases/${b.dataset.fase}`;
    };

    // qué superficies mostrar: la fase elegida fuerte, las anteriores tenues
    const idx = F.indexOf(sel);
    const capas = [];
    if (sel.tipo === "actual") {
      for (const id of sel.incluye) { const f = F.find((x) => x.id === id); if (f) capas.push({ f, prev: false }); }
    } else {
      F.slice(0, idx + 1).forEach((f, i) => { if (f.superficies.length) capas.push({ f, prev: i < idx }); });
    }
    const filas = (sel.tipo === "actual" ? capas.map((c) => c.f) : [sel]).flatMap((f) => f.superficies.map((s) => ({ f, s })));
    $("#fase-info").innerHTML = `
      <h3>${esc(sel.nombre)}</h3>
      <p class="muted" style="margin:4px 0 0">${esc(sel.descripcion || "")}</p>
      ${(sel.proyectos || []).length ? `<p style="margin:6px 0 0;font-size:14px">Proyecto: ${sel.proyectos.map((id) => {
        const pr = S.proyectos.proyectos.find((x) => x.id === id);
        return `<a href="#proyectos">${esc(pr?.nombre || id)}</a>`;
      }).join(", ")}</p>` : ""}
      ${filas.length ? `<table>
        <thead><tr><th>N°</th><th>Planta</th><th>Tipo</th><th>Medidas</th><th class="num">m²</th>${sel.tipo === "actual" ? "<th>Etapa</th>" : ""}</tr></thead>
        <tbody>${filas.map(({ f, s }) => `<tr><td>${s.n}</td><td>${esc(nivelNombre(s.nivel))}</td><td>${esc(s.tipo)}</td><td>${esc(s.medidas)}</td><td class="num">${fmtM(s.m2)}</td>${sel.tipo === "actual" ? `<td><span style="color:${colorFase(f)}">●</span> ${esc(f.nombre)}</td>` : ""}</tr>`).join("")}
          <tr><td colspan="4"><strong>Total</strong></td><td class="num"><strong>${fmtM(sel.total_m2)}</strong></td>${sel.tipo === "actual" ? "<td></td>" : ""}</tr>
        </tbody></table>` : ""}`;

    const cont = $("#fase-planos");
    cont.innerHTML = "";
    for (const nivel of ["pb", "ent", "pa"]) {
      const fig = document.createElement("figure");
      fig.innerHTML = `<figcaption>${esc(nivelNombre(nivel))}</figcaption>`;
      const svg = el("svg", { viewBox: "-40 -40 1220 1760", role: "img", "aria-label": `${nivelNombre(nivel)}: ${sel.nombre}` });
      fig.appendChild(svg);
      cont.appendChild(fig);
      dibujarPlanta(svg, nivel, {
        mini: true,
        fase: (g) => {
          for (const { f, prev } of capas) {
            for (const s of f.superficies.filter((s) => s.nivel === nivel)) {
              el("polygon", { points: pts(s.poligono), class: `fase-poly ${prev ? "prev" : ""}`, style: `fill:${colorFase(f)};stroke:${colorFase(f)}` }, g);
              if (!prev) {
                const b = bbox(s.poligono);
                el("text", { x: b.cx, y: b.cy, class: "fase-n" }, g, s.n);
                el("text", { x: b.cx, y: b.cy + 30, class: "fase-m2" }, g, `${fmtM(s.m2)} m²`);
              }
            }
          }
        },
      });
    }
  }

  // ---------- proyectos ----------
  const ESTADOS = ["idea", "planificado", "en-curso", "terminado", "descartado"];
  /** Suma ítems no condicionales. Devuelve mínimos y máximos en ARS y USD. */
  function sumar(items) {
    const r = { ars: 0, usd: 0, arsMax: 0, usdMax: 0 };
    for (const i of items) {
      if (i.condicional) continue;
      const max = i.monto_max ?? i.monto;
      r.ars += toARS(i.monto, i.moneda); r.usd += toUSD(i.monto, i.moneda);
      r.arsMax += toARS(max, i.moneda); r.usdMax += toUSD(max, i.moneda);
    }
    return r;
  }
  const subtotales = (p) => sumar(p.presupuesto || []);
  const rango = (min, max, cur) => Math.round(min) === Math.round(max) ? fmtMoney(min, cur) : `${fmtMoney(min, cur)} – ${fmtMoney(max, cur).replace(/^(US)?\$ /, "")}`;
  function renderProyectos() {
    const P = S.proyectos.proyectos;
    const fe = $("#f-estado"), fa = $("#f-ambiente");
    if (fe.options.length === 1) {
      fe.insertAdjacentHTML("beforeend", ESTADOS.map((e) => `<option value="${e}">${e}</option>`).join(""));
      const usados = [...new Set(P.flatMap((p) => p.ambientes || []))];
      fa.insertAdjacentHTML("beforeend", usados.map((id) => `<option value="${id}">${esc(ambiente(id)?.nombre || id)}</option>`).join(""));
      fe.onchange = fa.onchange = renderProyectos;
    }
    const lista = P.filter((p) => (!fe.value || p.estado === fe.value) && (!fa.value || (p.ambientes || []).includes(fa.value)));
    const box = $("#proyectos");
    if (!lista.length) { box.innerHTML = `<div class="empty">No hay proyectos con ese filtro.</div>`; return; }
    box.innerHTML = lista.map(tarjetaProyecto).join("");
  }

  function tareasHTML(p) {
    const grupos = [];
    for (const x of p.tareas || []) {
      const g = x.grupo || "";
      let gr = grupos.find((y) => y.nombre === g);
      if (!gr) grupos.push(gr = { nombre: g, items: [] });
      gr.items.push(x);
    }
    return grupos.map((g) => `${g.nombre ? `<p class="t-grupo">${esc(g.nombre)}</p>` : ""}
      <ul class="tareas">${g.items.map((x) => `<li class="${x.estado}"><span class="chk"></span><span>${esc(x.titulo)}${x.responsable ? ` <span class="muted">· ${esc(x.responsable)}</span>` : ""}${x.fecha ? ` <span class="muted">· ${esc(x.fecha)}</span>` : ""}</span></li>`).join("")}</ul>`).join("");
  }

  const partidasHTML = (items) => `<table class="mini-tabla">${items.map((i) => `<tr class="${i.condicional ? "cond" : ""}"><td>${esc(i.concepto)}</td><td class="num">${rango(i.monto, i.monto_max ?? i.monto, i.moneda)}</td></tr>`).join("")}</table>`;
  const materialesHTML = (mat) => `<div class="tabla-wrap"><table class="mini-tabla">
          <thead><tr><th>Producto</th><th>Para qué</th><th>Cant.</th><th class="num">Subtotal</th></tr></thead>
          ${mat.map((m) => `<tr><td>${m.url ? `<a href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.producto)}</a>` : esc(m.producto)}<br><span class="muted">${esc(m.rubro)} · ${esc(m.proveedor || "")}</span></td><td>${esc(m.para)}</td><td>${esc(m.cantidad)}</td><td class="num">${m.subtotal ? fmtMoney(m.subtotal, "ARS") : "–"}</td></tr>`).join("")}
        </table></div>`;
  /** Variante del proyecto con su propio presupuesto: se muestra aparte y no suma al total. */
  function alternativaHTML(a) {
    const st = sumar(a.presupuesto || []);
    const mat = a.materiales || [];
    return `<details class="alternativa"><summary>Alternativa: ${esc(a.nombre)} · ${rango(st.ars, st.arsMax, "ARS")}</summary>
      ${a.descripcion ? `<p>${esc(a.descripcion)}</p>` : ""}
      ${(a.medidas || []).length ? `<dl class="kv">${a.medidas.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : ""}
      ${(a.presupuesto || []).length ? `<p class="t-grupo">Presupuesto por partida</p>${partidasHTML(a.presupuesto)}
        <div class="subtotal"><span class="muted">Total de la alternativa</span><span>${rango(st.ars, st.arsMax, "ARS")}<br><span class="muted">${rango(st.usd, st.usdMax, "USD")}</span></span></div>` : ""}
      ${mat.length ? `<p class="t-grupo">Materiales (${fmtMoney(mat.reduce((x, m) => x + (m.subtotal || 0), 0), "ARS")})</p>${materialesHTML(mat)}` : ""}
      ${(a.notas || []).length ? `<ul class="mini">${a.notas.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}
    </details>`;
  }

  function tarjetaProyecto(p) {
    const t = tareasDe(p);
    const st = subtotales(p);
    const cond = (p.presupuesto || []).filter((i) => i.condicional);
    const fase = p.fase && S.fases.fases.find((f) => f.id === p.fase);
    const niveles = [...new Set((p.overlay || []).map((o) => o.nivel))];
    const mat = p.materiales || [];
    const totMat = mat.reduce((a, m) => a + (m.subtotal || 0), 0);
    return `<article class="card" id="proy-${p.id}">
      <div class="badges"><span class="badge ${p.estado}">${esc(p.estado)}</span>${p.prioridad ? `<span class="badge ${p.prioridad}">prioridad ${esc(p.prioridad)}</span>` : ""}${fase ? `<a class="badge futura" href="#fases/${fase.id}">fase: ${esc(fase.nombre)}</a>` : ""}</div>
      <h3>${esc(p.nombre)}</h3>
      ${p.version ? `<span class="muted" style="font-size:12px">${esc(p.version)}</span>` : ""}
      <p>${esc(p.descripcion || "")}</p>
      ${p.aviso ? `<p class="aviso" style="margin:0">${esc(p.aviso)}</p>` : ""}
      ${(p.ambientes || []).length ? `<div class="chips">${p.ambientes.map((id) => `<a href="#plano?amb=${id}">${esc(ambiente(id)?.nombre || id)}</a>`).join("")}</div>` : ""}
      ${p.abrir ? `<div class="ver-plano"><a href="${esc(p.abrir.href)}">${esc(p.abrir.texto)}</a></div>` : ""}
      ${niveles.length ? `<div class="ver-plano">Ver el cambio en el plano: ${niveles.map((n) => `<a href="#plano/${n}">${esc(nivelNombre(n))}</a>`).join(" · ")}</div>` : ""}
      ${t.total ? `<div><div class="bar" title="${t.hechas} de ${t.total} tareas"><span style="width:${(100 * t.hechas / t.total).toFixed(0)}%"></span></div>
        <span class="muted" style="font-size:12px">${t.hechas} de ${t.total} tareas</span></div>` : ""}
      ${(p.medidas || []).length ? `<details><summary>Medidas clave</summary><dl class="kv">${p.medidas.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></details>` : ""}
      ${t.total ? (t.total > 6 ? `<details><summary>Tareas (${t.total})</summary>${tareasHTML(p)}</details>` : tareasHTML(p)) : ""}
      ${(p.presupuesto || []).length ? `<details><summary>Presupuesto por partida</summary>${partidasHTML(p.presupuesto)}</details>` : ""}
      ${mat.length ? `<details><summary>Materiales (${mat.length} ítems · ${fmtMoney(totMat, "ARS")})</summary>${materialesHTML(mat)}</details>` : ""}
      ${(p.notas || []).length ? `<details><summary>Notas y decisiones</summary><ul class="mini">${p.notas.map((n) => `<li>${esc(n)}</li>`).join("")}</ul></details>` : ""}
      ${(p.alternativas || []).map(alternativaHTML).join("")}
      <div class="subtotal"><span class="muted">Presupuesto</span><span>${(p.presupuesto || []).length ? `${rango(st.ars, st.arsMax, "ARS")}<br><span class="muted">${rango(st.usd, st.usdMax, "USD")}</span>` : "sin cargar"}</span></div>
      ${cond.length ? `<div class="muted" style="font-size:12px">Más ${cond.map((i) => `${rango(i.monto, i.monto_max ?? i.monto, i.moneda)} si hace falta: ${esc(i.concepto.toLowerCase())}`).join("; ")}.</div>` : ""}
    </article>`;
  }

  // ---------- presupuesto ----------
  function renderPresupuesto() {
    const P = S.proyectos.proyectos;
    const items = P.flatMap((p) => (p.presupuesto || []).map((i) => ({ p, i })));
    const todos = items.map((x) => x.i);
    const total = sumar(todos);
    const por = (e) => sumar(todos.filter((i) => i.estado === e));
    const t = S.config.tipo_cambio;
    const tile = (k, r) => `<div class="tot"><div class="k">${k}</div><div class="v">${rango(r.ars, r.arsMax, "ARS")}</div><div class="v2">${rango(r.usd, r.usdMax, "USD")}</div></div>`;
    $("#totales").innerHTML = tile("Total", total) + tile("Estimado", por("estimado")) + tile("Cotizado", por("cotizado")) + tile("Pagado", por("pagado")) +
      `<div class="tot"><div class="k">Tipo de cambio</div><div class="v">$ ${tc().toLocaleString("es-AR")}</div><div class="v2">por US$ · ${esc(t.fecha || "")} · ${esc(t.fuente || "")}</div></div>`;
    const box = $("#presupuesto");
    if (!items.length) {
      box.innerHTML = `<div class="empty">
        <p><strong>Todavía no hay presupuestos cargados.</strong> Agregá ítems en la lista <code>presupuesto</code> de cada proyecto en <code>data/proyectos.json</code>. Cada ítem va en su moneda original y la página calcula el equivalente con el tipo de cambio de <code>data/config.json</code>.</p>
        <pre>"presupuesto": [
  { "concepto": "Destapación y cámara nueva", "proveedor": "Plomero X",
    "monto": 350000, "moneda": "ARS", "estado": "cotizado", "fecha": "2026-12-01" },
  { "concepto": "Inodoro y bidet", "proveedor": "Corralón Y",
    "monto": 420, "monto_max": 600, "moneda": "USD", "estado": "estimado" }
]</pre></div>`;
      return;
    }
    let rows = "";
    for (const p of P.filter((p) => (p.presupuesto || []).length)) {
      const st = subtotales(p);
      rows += `<tr class="grupo"><td colspan="4"><a href="#proyectos">${esc(p.nombre)}</a></td><td class="num">${rango(st.ars, st.arsMax, "ARS")}</td><td class="num">${rango(st.usd, st.usdMax, "USD")}</td></tr>`;
      rows += p.presupuesto.map((i) => {
        const max = i.monto_max ?? i.monto;
        return `<tr class="${i.condicional ? "cond" : ""}">
          <td class="concepto">${esc(i.concepto)}${i.condicional ? ' <span class="badge">condicional, no suma</span>' : ""}</td><td>${esc(i.proveedor || "")}</td><td><span class="badge">${esc(i.estado)}</span></td>
          <td class="num">${rango(i.monto, max, i.moneda)}</td><td class="num">${rango(toARS(i.monto, i.moneda), toARS(max, i.moneda), "ARS")}</td><td class="num">${rango(toUSD(i.monto, i.moneda), toUSD(max, i.moneda), "USD")}</td></tr>`;
      }).join("");
    }
    box.innerHTML = `<div class="tabla-wrap"><table class="tabla">
      <thead><tr><th>Concepto</th><th>Proveedor</th><th>Estado</th><th class="num">Monto original</th><th class="num">En ARS</th><th class="num">En USD</th></tr></thead>
      <tbody>${rows}</tbody></table></div>`;
  }

  init();
})();
