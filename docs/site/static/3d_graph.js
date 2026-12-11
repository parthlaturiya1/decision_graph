/* DecisionGraph viewer: clustered 3D graph, receipts, and live pre-flight checks. */
(() => {
  const $ = id => document.getElementById(id);
  const view = $("view"), statusEl = $("status"), tipEl = $("node-tip");
  const STATIC_DATA_URL = window.DG_STATIC_DATA_URL || null;
  const staticDataPromise = STATIC_DATA_URL
    ? fetch(STATIC_DATA_URL, { cache: "no-store" }).then(r => {
        if (!r.ok) throw new Error(`snapshot returned ${r.status}`);
        return r.json();
      })
    : null;

  if (!window.THREE) {
    statusEl.textContent = "3D renderer unavailable: Three.js did not load.";
    return;
  }

  const COLORS = {
    Source: 0x4de2ff, Evidence: 0x3ddc97, Decision: 0xffc65c, Component: 0xa78bfa,
    File: 0x38bdf8, Commit: 0xf472b6, Task: 0xff5470, Person: 0x8b9bb4, Agent: 0xfacc15,
  };
  const REL_COLORS = {
    SUPPORTED_BY: 0x3ddc97, FROM: 0x4de2ff, CONSTRAINS: 0xffc65c, PART_OF: 0xa78bfa,
    OWNS: 0x8b9bb4, TOUCHES: 0xf472b6, IMPLEMENTS: 0xf472b6, SUPERSEDES: 0xa78bfa,
    CONFLICTS_WITH: 0xff5470, DEPENDS_ON: 0xffc65c, BLOCKS: 0xff5470,
    ASSIGNED_TO: 0x8b9bb4, PROPOSED: 0xfacc15,
  };
  const SIZES = { Decision: 11.5, Component: 10, File: 4.6, Evidence: 5, Source: 5,
    Commit: 3.6, Task: 4.4, Person: 5.6, Agent: 6.5 };
  // Extra radius per layer, measured from the parent node.
  const LAYER = { Person: -92, Component: 0, File: 62, Decision: 100, Evidence: 54,
    Source: 56, Task: 62, Commit: 46, Agent: -150 };
  const PARENT_TYPE = { Decision: "Component", File: "Component", Person: "Component",
    Evidence: "Decision", Source: "Evidence", Commit: "File", Task: "Decision" };

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x060a12, 0.00085);
  const camera = new THREE.PerspectiveCamera(52, innerWidth / innerHeight, 1, 4000);
  const HOME = new THREE.Vector3(0, 330, 735);
  camera.position.copy(HOME);
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setSize(innerWidth, innerHeight);
  view.appendChild(renderer.domElement);
  const controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.07;
  controls.minDistance = 120;
  controls.maxDistance = 1900;
  controls.autoRotate = true;
  controls.autoRotateSpeed = 0.35;
  controls.target.set(0, 65, 0);
  scene.add(new THREE.AmbientLight(0xffffff, 0.8));
  const key = new THREE.PointLight(0x9ad7ff, 2.2, 2600);
  key.position.set(120, 620, 420);
  scene.add(key);
  const rim = new THREE.PointLight(0x3ddc97, 1.1, 1800);
  rim.position.set(-520, -260, -420);
  scene.add(rim);

  const RING = new THREE.Group();
  scene.add(RING);
  [170, 270, 380].forEach(radius => {
    const points = [];
    for (let i = 0; i <= 96; i++) {
      const a = (i / 96) * Math.PI * 2;
      points.push(new THREE.Vector3(Math.cos(a) * radius, (radius - 170) * 0.62, Math.sin(a) * radius));
    }
    RING.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),
      new THREE.LineBasicMaterial({ color: 0x1d3050, transparent: true, opacity: 0.6 })));
  });
  const core = new THREE.Mesh(new THREE.SphereGeometry(3, 12, 12),
    new THREE.MeshBasicMaterial({ color: 0x4de2ff }));
  core.position.set(0, -55, 0);
  scene.add(core);

  function glowTexture() {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 128;
    const ctx = canvas.getContext("2d");
    const grad = ctx.createRadialGradient(64, 64, 2, 64, 64, 64);
    grad.addColorStop(0, "rgba(255,255,255,0.85)");
    grad.addColorStop(0.35, "rgba(255,255,255,0.28)");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 128, 128);
    return new THREE.CanvasTexture(canvas);
  }
  const GLOW = glowTexture();

  const ray = new THREE.Raycaster();
  const pointer = new THREE.Vector2(-10, -10);
  let graphNodes = [], graphEdges = [], nodeById = new Map(), adj = new Map();
  let meshes = [], labels = [], particles = [], lines = [];
  let selectedId = null, hoverId = null, pointerDown = null;

  const typeOf = node => (node.labels || []).find(l => COLORS[l] !== undefined) || "Person";
  const idOf = node => node.entity_id ?? node.id;

  /* ---------- layout: components on a ring, children fanned outward ---------- */
  function layout(nodes, edges) {
    const byId = new Map(nodes.map(n => [n.id, n]));
    const links = new Map(nodes.map(n => [n.id, []]));
    for (const e of edges) {
      if (!links.has(e.source) || !links.has(e.target)) continue;
      links.get(e.source).push({ id: e.target, type: e.type });
      links.get(e.target).push({ id: e.source, type: e.type });
    }
    const R = 172;
    const components = nodes.filter(n => typeOf(n) === "Component")
      .sort((a, b) => String(idOf(a)).localeCompare(String(idOf(b))));
    const place = new Map();
    components.forEach((c, i) => place.set(c.id, {
      angle: -Math.PI / 2 + (i / Math.max(1, components.length)) * Math.PI * 2,
      // Stagger neighbouring sectors so their children do not collide.
      radius: R + [0, 40, -34, 22, -18][i % 5],
    }));
    for (const type of ["Decision", "File", "Person", "Commit", "Task", "Evidence", "Source"]) {
      const groups = new Map();
      for (const node of nodes) {
        if (typeOf(node) !== type) continue;
        const parentType = PARENT_TYPE[type];
        const parent = links.get(node.id).map(l => byId.get(l.id))
          .find(n => n && typeOf(n) === parentType);
        if (!parent || !place.has(parent.id)) continue;
        if (!groups.has(parent.id)) groups.set(parent.id, []);
        groups.get(parent.id).push(node);
      }
      for (const [parentId, children] of groups) {
        children.sort((a, b) => String(idOf(a)).localeCompare(String(idOf(b))));
        const anchor = place.get(parentId);
        const n = children.length;
        const step = n > 1 ? Math.min(0.52, 2.2 / n) : 0;
        children.forEach((child, i) => place.set(child.id, {
          angle: anchor.angle + (i - (n - 1) / 2) * step,
          radius: anchor.radius + LAYER[type],
        }));
      }
    }
    const positions = new Map();
    for (const node of nodes) {
      const type = typeOf(node);
      const spot = place.get(node.id) || { angle: 0, radius: type === "Agent" ? 0 : 120 };
      positions.set(node.id, new THREE.Vector3(
        Math.cos(spot.angle) * spot.radius - 46,
        (spot.radius - R) * 0.72 + (type === "Agent" ? -70 : 0),
        Math.sin(spot.angle) * spot.radius,
      ));
    }
    return { positions, links };
  }

  function textTexture(text, color) {
    const canvas = document.createElement("canvas");
    canvas.width = 512; canvas.height = 96;
    const ctx = canvas.getContext("2d");
    ctx.font = "600 30px Inter, Segoe UI, sans-serif";
    ctx.fillStyle = color || "#e6efff";
    ctx.shadowColor = "#000"; ctx.shadowBlur = 7;
    ctx.fillText(String(text).slice(0, 21), 6, 62);
    const texture = new THREE.CanvasTexture(canvas);
    texture.minFilter = THREE.LinearFilter;
    return texture;
  }

  function clearGraph() {
    for (const obj of [...meshes, ...labels, ...particles, ...lines]) {
      scene.remove(obj);
      obj.geometry?.dispose();
      obj.material?.map?.dispose();
      obj.material?.dispose();
    }
    meshes = []; labels = []; particles = []; lines = [];
  }

  function draw(graph) {
    clearGraph();
    graphNodes = graph.nodes;
    graphEdges = graph.edges;
    nodeById = new Map(graphNodes.map(n => [n.entity_id ?? n.id, n]));
    const { positions, links } = layout(graphNodes, graph.edges);
    adj = links;
    const degree = id => (links.get(id) || []).length;
    const positionsByVisualId = new Map();

    for (const node of graphNodes) {
      const position = positions.get(node.id);
      if (!position) continue;
      positionsByVisualId.set(node.id, position);
      const type = typeOf(node);
      const color = COLORS[type] || 0x8b9bb4;
      const radius = (SIZES[type] || 6) * (1 + Math.min(0.5, Math.log1p(degree(node.id)) * 0.16));
      const mesh = new THREE.Mesh(
        new THREE.SphereGeometry(radius, type === "Decision" || type === "Component" ? 24 : 14,
          type === "Decision" || type === "Component" ? 24 : 14),
        new THREE.MeshStandardMaterial({
          color, emissive: color, emissiveIntensity: type === "Decision" ? 0.55 : 0.3,
          roughness: 0.34, metalness: 0.15,
        }));
      mesh.position.copy(position);
      mesh.userData = { node, type };
      scene.add(mesh); meshes.push(mesh);

      if (type === "Decision" || type === "Component") {
        const halo = new THREE.Sprite(new THREE.SpriteMaterial({
          map: GLOW, color, transparent: true, opacity: type === "Decision" ? 0.42 : 0.24,
          blending: THREE.AdditiveBlending, depthWrite: false, depthTest: false,
        }));
        halo.position.copy(position);
        halo.scale.setScalar(type === "Decision" ? radius * 5.2 : radius * 4.2);
        scene.add(halo); labels.push(halo);

        const label = new THREE.Sprite(new THREE.SpriteMaterial({
          map: textTexture(node.title || node.name || node.id,
            type === "Decision" ? "#fff0cf" : "#e2d8ff"),
          transparent: true, depthTest: false, opacity: 1,
        }));
        label.position.copy(position).add(new THREE.Vector3(0, radius + 15, 0));
        label.scale.set(type === "Decision" ? 132 : 104, type === "Decision" ? 25 : 20, 1);
        scene.add(label); labels.push(label);
      }
    }

    for (const edge of graph.edges) {
      const start = positionsByVisualId.get(edge.source);
      const end = positionsByVisualId.get(edge.target);
      if (!start || !end) continue;
      const color = REL_COLORS[edge.type] || 0x7d90ad;
      const line = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints([start, end]),
        new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.4,
          blending: THREE.AdditiveBlending, depthWrite: false }));
      line.userData = { source: edge.source, target: edge.target };
      scene.add(line); lines.push(line);
      if (graph.edges.length <= 320) {
        const particle = new THREE.Mesh(new THREE.SphereGeometry(1.9, 6, 6),
          new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.85 }));
        particle.userData = { start, end, phase: Math.random(), speed: 0.12 + Math.random() * 0.16 };
        scene.add(particle); particles.push(particle);
      }
    }

    $("decisions").textContent =
      graph.nodes.filter(n => (n.labels || []).includes("Decision")).length;
    statusEl.textContent =
      `${graph.nodes.length} entities · ${graph.edges.length} typed links · valid ` +
      `${String(graph.valid_as_of).slice(0, 10)} · recorded ${String(graph.effective_as_of).slice(0, 10)}`;
  }

  /* ---------- API (live server, or the static read-only snapshot) ---------- */
  async function apiJson(url) {
    if (staticDataPromise) {
      const data = await staticDataPromise;
      const parsed = new URL(url, location.href);
      if (parsed.pathname === "/api/graph") {
        const valid = parsed.searchParams.get("valid_as_of") || data.graph.valid_as_of;
        const effective = parsed.searchParams.get("effective_as_of") || data.graph.effective_as_of;
        const nodes = data.graph.nodes.filter(node => {
          const vf = node.valid_from || "", vu = node.valid_until || "";
          const ef = node.effective_from || node.decided_at || "", eu = node.effective_until || "";
          return !(vf && vf > valid) && !(vu && vu <= valid) && !(ef && ef > effective) && !(eu && eu <= effective);
        });
        const visible = new Set(nodes.map(n => n.id));
        return { ...data.graph, nodes, edges: data.graph.edges.filter(e => visible.has(e.source) && visible.has(e.target)),
          valid_as_of: valid, effective_as_of: effective };
      }
      if (parsed.pathname === "/api/health") return data.health;
      if (parsed.pathname === "/api/evidence-gaps") return data.gaps;
      if (parsed.pathname === "/api/contradictions") return data.contradictions;
      const blast = parsed.pathname.match(/\/api\/blast-radius\/([^/]+)$/);
      if (blast) {
        const id = decodeURIComponent(blast[1]);
        if (!data.blasts || !data.blasts[id]) throw new Error(`no snapshot for decision ${id}`);
        return data.blasts[id];
      }
      throw new Error(`unsupported snapshot endpoint: ${parsed.pathname}`);
    }
    const response = await fetch(url, { cache: "no-store" });
    const body = await response.text();
    if (!response.ok) throw new Error(`${url} returned ${response.status}: ${body.slice(0, 220)}`);
    try { return JSON.parse(body); } catch { throw new Error(`${url} returned invalid JSON`); }
  }

  /* ---------- selection and highlighting ---------- */
  function neighbourhood(startId, depth = 2) {
    const seen = new Set([startId]);
    let frontier = [startId];
    for (let d = 0; d < depth; d++) {
      const next = [];
      for (const id of frontier) {
        for (const link of adj.get(id) || []) {
          if (seen.has(link.id)) continue;
          seen.add(link.id); next.push(link.id);
        }
      }
      frontier = next;
    }
    return seen;
  }

  function highlight(startId) {
    selectedId = startId;
    const active = startId ? neighbourhood(startId, 2) : null;
    controls.autoRotate = !startId;
    for (const line of lines) {
      const on = active && (active.has(line.userData.source) && active.has(line.userData.target));
      line.material.color.set(on ? 0x6ff2ff : 0x3d4c66);
      line.material.opacity = active ? (on ? 0.95 : 0.07) : 0.4;
    }
    for (const mesh of meshes) {
      const id = mesh.userData.node.id;
      const on = !active || active.has(id);
      mesh.material.emissiveIntensity = active ? (on ? 0.9 : 0.06) : (mesh.userData.type === "Decision" ? 0.55 : 0.3);
      mesh.material.transparent = !!active && !on;
      mesh.material.opacity = on ? 1 : 0.28;
    }
    for (const label of labels) {
      if (label.material.blending === THREE.AdditiveBlending) label.material.opacity = active ? 0.12 : 0.5;
      else label.material.opacity = active ? 0.2 : 1;
    }
  }

  function receiptCard(id, result) {
    const decision = result.decision || {}, receipt = result.receipt || {};
    const trail = result.trail || {};
    const owners = trail.owners || receipt.owners || [];
    const wrap = document.createElement("div");
    wrap.className = "card";

    const idEl = document.createElement("div");
    idEl.className = "id"; idEl.textContent = `${decision.id || id} · ${decision.status || ""}`;
    const title = document.createElement("h3"); title.textContent = decision.title || id;
    wrap.append(idEl, title);

    const rationale = document.createElement("div");
    rationale.className = "muted"; rationale.style.marginTop = "6px";
    rationale.textContent = decision.rationale || receipt.rationale || "No rationale recorded.";
    wrap.append(rationale);

    const owner = document.createElement("div");
    owner.className = "meta"; owner.innerHTML = `Owner · <b>${owners.length ? owners.join(", ") : "unassigned"}</b>`;
    wrap.append(owner);

    for (const evidence of receipt.evidence || []) {
      if (!evidence || !evidence.quote) continue;
      const quote = document.createElement("blockquote");
      quote.textContent = `“${evidence.quote}”`;
      const cite = document.createElement("cite");
      cite.textContent = `${evidence.source_ref || evidence.source_id || "source"} · chars ${evidence.span_start}–${evidence.span_end}`;
      quote.append(cite);
      wrap.append(quote);
    }
    if (!(receipt.evidence || []).some(e => e && e.quote)) {
      const gap = document.createElement("div");
      gap.className = "meta"; gap.style.color = "#ffc65c";
      gap.textContent = "Evidence gap · no source quote is attached.";
      wrap.append(gap);
    }

    const trailLines = [];
    for (const older of trail.supersedes || []) trailLines.push(`Supersedes ${older.id} ${older.title}`);
    for (const newer of trail.superseded_by || []) trailLines.push(`Superseded by ${newer.id} ${newer.title}`);
    for (const conflict of trail.conflicts || []) trailLines.push(`Conflicts with ${conflict.id} ${conflict.title}`);
    for (const commit of (trail.commits || []).slice(0, 3)) trailLines.push(`Commit ${String(commit.sha).slice(0, 8)} ${commit.message}`);
    if (trailLines.length) {
      const trailEl = document.createElement("div");
      trailEl.className = "trail";
      trailEl.innerHTML = trailLines.map(line => `<div>${escapeHtml(line)}</div>`).join("");
      wrap.append(trailEl);
    }
    return wrap;
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  async function selectDecision(id) {
    try {
      const result = await apiJson(`/api/blast-radius/${encodeURIComponent(id)}`);
      highlight(`Decision:${id}`);
      const detail = $("detail");
      detail.replaceChildren(receiptCard(id, result));
      const components = (result.nodes || []).filter(n => (n.labels || []).includes("Component"));
      if (components.length) {
        const jump = document.createElement("button");
        jump.type = "button"; jump.textContent = "Check a change to " + components[0].entity_id;
        jump.style.width = "100%"; jump.style.marginTop = "9px";
        jump.addEventListener("click", () => {
          $("guard-component").value = components[0].entity_id;
          switchTab("check");
          $("plan").focus();
        });
        detail.firstChild.append(jump);
      }
    } catch (error) { statusEl.textContent = `Decision lookup failed: ${error.message}`; }
  }

  /* ---------- pre-flight check ---------- */
  function verdictHtml(report) {
    if (report.error) return `<div class="verdict blocked"><div class="verdict-top"><span class="pill blocked">ERROR</span>
      <span class="verdict-title">${escapeHtml(report.error)}</span></div></div>`;
    const blocked = report.verdict === "blocked";
    const matches = report.matches || [];
    const head = `<div class="verdict-top">
        <span class="pill ${blocked ? "blocked" : "clear"}">${blocked ? "BLOCKED" : "CLEAR"}</span>
        <span class="verdict-title">${blocked
          ? `${matches.length} active decision${matches.length > 1 ? "s" : ""} forbids this plan`
          : `No stored rule matched · ${report.checked} active decision${report.checked === 1 ? "" : "s"} checked`}</span>
      </div>`;
    const body = matches.map(m => {
      const d = m.decision || {};
      const receipts = (m.receipts || []).map(r =>
        `<blockquote>“${escapeHtml(r.quote)}”<cite>${escapeHtml(r.source || r.source_id || "source")}</cite></blockquote>`).join("");
      const trail = [];
      for (const o of m.supersedes || []) trail.push(`Supersedes ${o.id} ${o.title}`);
      for (const n of m.superseded_by || []) trail.push(`Superseded by ${n.id} ${n.title}`);
      for (const c of m.conflicts || []) trail.push(`Conflicts with ${c.id} ${c.title}`);
      for (const c of (m.commits || []).slice(0, 2)) trail.push(`Commit ${String(c.sha).slice(0, 8)} ${c.message}`);
      return `<div class="match">
          <div class="match-head"><span class="match-id">${escapeHtml(d.id)}</span>
            <span class="match-title">${escapeHtml(d.title || "")}</span></div>
          <div class="hit">matched “${escapeHtml(m.matched)}”</div>
          <div class="meta">${escapeHtml(d.rationale || "")}</div>
          <div class="meta">Owner · <b>${escapeHtml((m.owners || []).join(", ") || "unassigned")}</b></div>
          ${receipts || '<div class="meta" style="color:#ffc65c">Evidence gap · no source quote is attached.</div>'}
          ${trail.length ? `<div class="meta">${trail.map(t => escapeHtml(t)).join(" · ")}</div>` : ""}
        </div>`;
    }).join("");
    const queries = report.queries
      ? `<details><summary>See the Cypher that produced this verdict</summary><pre>${escapeHtml(
          Object.values(report.queries).join("\n\n"))}</pre></details>`
      : "";
    const note = report.verdict === "clear"
      ? `<div class="tiny" style="margin-top:9px">Deterministic check over stored forbid patterns. It does not guess at free-text intent.</div>`
      : `<div class="tiny" style="margin-top:9px">Fix the plan or record a new decision that supersedes the blocker.</div>`;
    return `<div class="verdict ${blocked ? "blocked" : "clear"}">${head}${body}${queries}${note}</div>`;
  }

  async function runGuard() {
    const component = $("guard-component").value;
    const plan = $("plan").value.trim();
    const out = $("guard-result");
    if (!component || !plan) {
      out.innerHTML = `<div class="empty">Choose a component and describe the change.</div>`;
      return;
    }
    out.innerHTML = `<div class="empty">Tracing decisions, evidence, owners and history…</div>`;
    try {
      const report = staticDataPromise
        ? await guardFromSnapshot(component, plan)
        : await apiJson(`/api/guard?component=${encodeURIComponent(component)}&plan=${encodeURIComponent(plan)}`);
      out.innerHTML = verdictHtml(report);
      const first = (report.matches || [])[0];
      if (first) {
        highlight(`Decision:${first.decision.id}`);
        const detail = $("detail");
        detail.replaceChildren();
        const result = staticDataPromise
          ? (await staticDataPromise).blasts?.[first.decision.id]
          : await apiJson(`/api/blast-radius/${encodeURIComponent(first.decision.id)}`);
        if (result) detail.append(receiptCard(first.decision.id, result));
      } else {
        highlight(null);
      }
    } catch (error) {
      out.innerHTML = verdictHtml({ error: error.message });
    }
  }

  async function guardFromSnapshot(component, plan) {
    const data = await staticDataPromise;
    const nodes = data.graph.nodes;
    const componentIds = new Set(nodes
      .filter(n => typeOf(n) === "Component" && String(idOf(n)) === component)
      .map(n => n.id));
    const byVisual = new Map(nodes.map(n => [n.id, n]));
    const candidates = new Set();
    for (const edge of data.graph.edges) {
      if (edge.type === "CONSTRAINS" && componentIds.has(edge.target)) candidates.add(edge.source);
    }
    const matches = [];
    for (const visualId of candidates) {
      const node = byVisual.get(visualId);
      if (!node || node.status !== "active") continue;
      for (const pattern of node.forbid_patterns || []) {
        let regex;
        try { regex = new RegExp(pattern, "i"); } catch { continue; }
        const hit = regex.exec(plan);
        if (!hit) continue;
        const blast = (data.blasts || {})[node.entity_id] || {};
        const receipt = blast.receipt || {}, trail = blast.trail || {};
        matches.push({
          decision: { id: node.entity_id, title: node.title, rationale: (blast.decision || {}).rationale || node.rationale, status: node.status },
          matched: hit[0],
          receipts: (receipt.evidence || []).filter(e => e && e.quote),
          owners: trail.owners || receipt.owners || [],
          supersedes: trail.supersedes || [], superseded_by: trail.superseded_by || [],
          conflicts: trail.conflicts || [], commits: trail.commits || [],
        });
      }
    }
    return { component, plan, verdict: matches.length ? "blocked" : "clear", checked: candidates.size, matches };
  }

  /* ---------- data loading ---------- */
  async function refresh() {
    statusEl.textContent = "Loading graph…";
    const valid = `${$("valid").value}T00:00:00Z`;
    const effective = `${$("system").value}T23:59:59Z`;
    try {
      draw(await apiJson(`/api/graph?valid_as_of=${encodeURIComponent(valid)}&effective_as_of=${encodeURIComponent(effective)}`));
    } catch (error) { statusEl.textContent = `Could not load graph: ${error.message}`; return; }
    try {
      const health = await apiJson("/api/health");
      $("score").textContent = health.health_score;
      $("health-status").textContent = `${health.status} · ${health.decision_count} decisions in the graph`;
    } catch { $("health-status").textContent = "Health check unavailable"; }
    try {
      const gaps = await apiJson("/api/evidence-gaps");
      const node = $("gaps"); node.textContent = gaps.length;
      node.className = gaps.length ? "warn" : "";
    } catch {}
    try {
      const conflicts = await apiJson("/api/contradictions");
      const node = $("conflicts"); node.textContent = conflicts.length;
      node.className = conflicts.length ? "bad" : "";
    } catch {}
    populateComponents();
  }

  function populateComponents() {
    const select = $("guard-component");
    const current = select.value;
    const components = graphNodes.filter(n => typeOf(n) === "Component")
      .map(n => String(idOf(n))).sort();
    select.replaceChildren();
    for (const id of components) {
      const option = document.createElement("option");
      option.value = id; option.textContent = id;
      select.append(option);
    }
    if (components.includes(current)) select.value = current;
    else if (components.includes("auth-sessions")) select.value = "auth-sessions";
  }

  /* ---------- UI wiring ---------- */
  function switchTab(name) {
    for (const tab of document.querySelectorAll(".tab")) tab.classList.toggle("active", tab.dataset.tab === name);
    for (const body of document.querySelectorAll(".tab-body")) body.classList.toggle("active", body.id === `tab-${name}`);
  }
  for (const tab of document.querySelectorAll(".tab")) {
    tab.addEventListener("click", () => switchTab(tab.dataset.tab));
  }

  for (const chip of document.querySelectorAll("#guard-examples .chip")) {
    chip.addEventListener("click", () => {
      $("plan").value = chip.textContent;
      const text = chip.textContent.toLowerCase();
      const target = $("guard-component");
      if (text.includes("catalog")) target.value = "catalog";
      else if (text.includes("payment")) target.value = "checkout";
      else if (text.includes("session") || text.includes("auth")) target.value = "auth-sessions";
      runGuard();
    });
  }
  $("run-guard").addEventListener("click", runGuard);
  $("plan").addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); runGuard(); }
  });
  $("refresh").addEventListener("click", refresh);
  $("valid").addEventListener("change", refresh);
  $("system").addEventListener("change", refresh);
  $("reset").addEventListener("click", () => { camera.position.copy(HOME); controls.target.set(0, 65, 0); highlight(null); });

  const search = $("decision-search"), results = $("search-results");
  search.addEventListener("input", () => {
    results.replaceChildren();
    const query = search.value.trim().toLocaleLowerCase();
    if (!query) return;
    const matches = graphNodes.filter(n => (n.labels || []).includes("Decision") &&
      `${n.title || ""} ${n.id || ""}`.toLocaleLowerCase().includes(query)).slice(0, 8);
    for (const node of matches) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `${node.id} · ${node.title}`;
      button.addEventListener("click", () => selectDecision(node.entity_id ?? node.id));
      results.append(button);
    }
    if (!matches.length) {
      const empty = document.createElement("div");
      empty.className = "empty"; empty.textContent = "No matching decisions.";
      results.append(empty);
    }
  });

  renderer.domElement.addEventListener("pointermove", event => {
    pointer.x = (event.clientX / innerWidth) * 2 - 1;
    pointer.y = -(event.clientY / innerHeight) * 2 + 1;
    ray.setFromCamera(pointer, camera);
    const hit = ray.intersectObjects(meshes)[0];
    if (!hit) {
      hoverId = null; tipEl.style.display = "none";
      renderer.domElement.style.cursor = "grab";
      return;
    }
    const node = hit.object.userData.node, type = hit.object.userData.type;
    hoverId = node.id;
    renderer.domElement.style.cursor = type === "Decision" ? "pointer" : "default";
    tipEl.style.display = "block";
    tipEl.style.left = `${Math.min(event.clientX + 15, innerWidth - 280)}px`;
    tipEl.style.top = `${Math.min(event.clientY + 15, innerHeight - 110)}px`;
    const title = node.title || node.name || node.path || node.message || node.quote || node.id;
    tipEl.innerHTML = `<div class="t">${type}</div><b>${escapeHtml(String(title).slice(0, 90))}</b>
      <div class="muted">${escapeHtml(String(node.id || ""))}${node.status ? " · " + escapeHtml(node.status) : ""}</div>`;
  });
  renderer.domElement.addEventListener("pointerdown", event => { pointerDown = { x: event.clientX, y: event.clientY }; });
  renderer.domElement.addEventListener("pointerup", event => {
    if (!pointerDown) return;
    const moved = Math.hypot(event.clientX - pointerDown.x, event.clientY - pointerDown.y);
    pointerDown = null;
    if (moved > 5) return;
    ray.setFromCamera(pointer, camera);
    const hit = ray.intersectObjects(meshes)[0];
    if (!hit) { highlight(null); return; }
    const node = hit.object.userData.node, type = hit.object.userData.type;
    if (type === "Decision") {
      switchTab("explore");
      selectDecision(node.entity_id ?? node.id);
    } else {
      highlight(node.id);
      statusEl.textContent = `${type} · ${node.title || node.name || node.path || node.id}`;
    }
  });
  addEventListener("keydown", event => {
    if (event.key === "Escape") { highlight(null); $("detail").replaceChildren(); }
  });
  addEventListener("resize", () => {
    camera.aspect = innerWidth / innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(innerWidth, innerHeight);
  });

  function applyDeepLink() {
    const params = new URLSearchParams(location.search);
    if (params.get("rotate") === "0") controls.autoRotate = false;
    const component = params.get("component"), plan = params.get("plan");
    if (component) $("guard-component").value = component;
    if (plan) $("plan").value = plan;
    if (params.get("check") === "1" && component && plan) runGuard();
    const decision = params.get("decision");
    if (decision) { switchTab("explore"); selectDecision(decision); }
  }

  const clock = new THREE.Clock();
  (function animate() {
    requestAnimationFrame(animate);
    const time = clock.getElapsedTime();
    for (const particle of particles) {
      particle.position.copy(particle.userData.start).lerp(particle.userData.end,
        (time * particle.userData.speed + particle.userData.phase) % 1);
    }
    controls.update();
    renderer.render(scene, camera);
  })();

  if (staticDataPromise) {
    $("mode-badge").textContent = "SNAPSHOT";
    staticDataPromise.catch(error => { statusEl.textContent = `Snapshot failed: ${error.message}`; });
  }
  refresh().then(applyDeepLink);
})();
