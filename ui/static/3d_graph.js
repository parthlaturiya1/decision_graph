(() => {
  const root = document.getElementById("view");
  const status = document.getElementById("status");
  if (!window.THREE) {
    status.textContent = "3D renderer unavailable: Three.js did not load.";
    return;
  }

  const colors = {
    SourceDocument: 0x00e5ff, Source: 0x00e5ff, Evidence: 0x00e676,
    Decision: 0xffab00, Component: 0x8b5cf6, File: 0x38bdf8,
    Commit: 0xf472b6, Task: 0xff1744, ImpactArea: 0xd500f9,
    Person: 0x8b9bb4, Agent: 0xfacc15
  };
  const relationColors = {
    EXTRACTED_FROM: 0x00e5ff, FROM: 0x00e5ff, SUPPORTED_BY: 0x00e676,
    CONSTRAINS: 0xffab00, CONFLICTS_WITH: 0xff1744, SUPERSEDES: 0x8b5cf6,
    PART_OF: 0x8b5cf6, DEPENDS_ON: 0xffab00, BLOCKS: 0xff1744,
    ASSIGNED_TO: 0x8b9bb4, OWNS: 0x8b9bb4, TOUCHES: 0xf472b6,
    IMPLEMENTS: 0xf472b6, PROPOSED: 0xfacc15
  };
  const depths = {
    SourceDocument: -150, Source: -150, Evidence: -75, Decision: 0,
    Component: 65, File: 115, Commit: 165, Task: 165, ImpactArea: 220,
    Person: 245, Agent: 245
  };

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x080d17, 0.0012);
  const camera = new THREE.PerspectiveCamera(55, innerWidth / innerHeight, 0.1, 2000);
  camera.position.set(0, 210, 590);
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setSize(innerWidth, innerHeight);
  root.appendChild(renderer.domElement);
  const controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  scene.add(new THREE.AmbientLight(0xffffff, 0.75));
  const light = new THREE.PointLight(0x88bbff, 1.7, 1000);
  light.position.set(20, 300, 250);
  scene.add(light);
  [-150, -50, 50, 150].forEach(z => {
    const grid = new THREE.GridHelper(520, 26, 0x30435f, 0x182338);
    grid.position.y = z;
    scene.add(grid);
  });

  const ray = new THREE.Raycaster();
  const mouse = new THREE.Vector2();
  const tip = document.getElementById("detail");
  let meshes = [], labels = [], particles = [], graphEdges = [], graphNodes = [];
  const typeOf = n => (n.labels || []).find(label => colors[label] !== undefined) || "Person";
  const posOf = (node, index) => {
    let hash = 0;
    for (const char of String(node.id)) hash = (hash * 31 + char.charCodeAt(0)) | 0;
    const angle = Math.abs(hash % 6283) / 1000;
    const radius = 55 + Math.abs((hash >> 8) % 160);
    return new THREE.Vector3(Math.cos(angle) * radius, depths[typeOf(node)] ?? 50,
      Math.sin(angle) * radius + (index % 4) * 8);
  };
  function textTexture(text) {
    const canvas = document.createElement("canvas");
    canvas.width = 512; canvas.height = 96;
    const ctx = canvas.getContext("2d");
    ctx.font = "24px Segoe UI"; ctx.fillStyle = "#e6efff";
    ctx.shadowColor = "#000"; ctx.shadowBlur = 5;
    ctx.fillText(String(text).slice(0, 30), 8, 58);
    return new THREE.CanvasTexture(canvas);
  }
  function clearGraph() {
    for (const object of [...meshes, ...labels, ...particles]) {
      scene.remove(object);
      object.geometry?.dispose();
      object.material?.map?.dispose();
      object.material?.dispose();
    }
    meshes = []; labels = []; particles = []; graphEdges = [];
  }
  function draw(graph) {
    clearGraph();
    graphNodes = graph.nodes;
    const positions = new Map();
    graph.nodes.forEach((node, index) => {
      const position = posOf(node, index);
      positions.set(node.id, position);
      const type = typeOf(node), color = colors[type] || 0x8b9bb4;
      const radius = type === "Decision" ? 14 : type === "Component" ? 11 : 8;
      const mesh = new THREE.Mesh(new THREE.SphereGeometry(radius, 20, 20),
        new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.28, roughness: 0.32 }));
      mesh.position.copy(position); mesh.userData.node = node; scene.add(mesh); meshes.push(mesh);
      if (["Decision", "Component"].includes(type) || (type === "File" && node.path === "src/auth/session_store.py")) {
        const label = new THREE.Sprite(new THREE.SpriteMaterial({ map: textTexture(node.title || node.name || node.path || node.id), transparent: true, depthTest: false }));
        label.position.copy(position).add(new THREE.Vector3(0, 19, 0));
        label.scale.set(86, 15, 1); scene.add(label); labels.push(label);
      }
    });
    graph.edges.forEach(edge => {
      const start = positions.get(edge.source), end = positions.get(edge.target);
      if (!start || !end) return;
      const color = relationColors[edge.type] || 0x8295b3;
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([start, end]),
        new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.48 }));
      line.userData = { source: edge.source, target: edge.target };
      scene.add(line); graphEdges.push(line);
      const particle = new THREE.Mesh(new THREE.SphereGeometry(2.5, 8, 8), new THREE.MeshBasicMaterial({ color }));
      particle.userData = { start, end, phase: Math.random() };
      scene.add(particle); particles.push(particle);
    });
    document.getElementById("decisions").textContent = graph.nodes.filter(n => (n.labels || []).includes("Decision")).length;
    status.textContent = `${graph.nodes.length} entities · ${graph.edges.length} links · valid ${graph.valid_as_of.slice(0, 10)} / recorded ${graph.effective_as_of.slice(0, 10)}`;
  }
  async function apiJson(url) {
    const response = await fetch(url, { cache: "no-store" });
    const body = await response.text();
    if (!response.ok) throw new Error(`${url} returned ${response.status}: ${body.slice(0, 240)}`);
    try { return JSON.parse(body); } catch { throw new Error(`${url} returned invalid JSON`); }
  }
  function showReceipt(result) {
    const receipt = result.receipt || {}, decision = result.decision || {};
    tip.style.display = "block"; tip.replaceChildren();
    const title = document.createElement("strong"); title.textContent = decision.title || decision.id || "Decision";
    const meta = document.createElement("div"); meta.className = "muted";
    meta.textContent = `${decision.status || ""} · ${(receipt.owners || []).join(", ") || "Owner unassigned"}`;
    const rationale = document.createElement("div"); rationale.className = "muted";
    rationale.style.marginTop = "7px"; rationale.textContent = receipt.rationale || "No rationale recorded.";
    const impact = document.createElement("div"); impact.className = "muted";
    impact.style.marginTop = "7px";
    impact.textContent = "Impact · " + (result.nodes || []).filter(n => n.id !== decision.id).map(n => n.title).join(" → ");
    tip.append(title, meta, rationale, impact);
    for (const evidence of receipt.evidence || []) {
      const quote = document.createElement("div"); quote.className = "quote"; quote.textContent = `“${evidence.quote}”`;
      const source = document.createElement("div"); source.className = "muted";
      source.textContent = `${evidence.source_ref || evidence.source_id || "Source"} · characters ${evidence.span_start}–${evidence.span_end}`;
      tip.append(quote, source);
    }
  }
  async function selectDecision(id) {
    try {
      const result = await apiJson(`/api/blast-radius/${encodeURIComponent(id)}`);
      const pathPairs = new Set();
      (result.paths || []).forEach(path => {
        for (let i = 1; i < path.length; i++) pathPairs.add([path[i - 1], path[i]].sort().join("\0"));
      });
      graphEdges.forEach(line => {
        const pair = [line.userData.source, line.userData.target].sort().join("\0");
        const active = pathPairs.has(pair);
        line.material.color.set(active ? 0x46e8ff : 0x53627a);
        line.material.opacity = active ? 0.95 : 0.12;
      });
      meshes.forEach(mesh => {
        const active = (result.nodes || []).some(node => node.id === mesh.userData.node.id);
        mesh.material.emissiveIntensity = active ? 0.8 : 0.08;
        mesh.material.opacity = active ? 1 : 0.48;
        mesh.material.transparent = !active;
      });
      showReceipt(result);
    } catch (error) { status.textContent = `Decision lookup failed: ${error.message}`; }
  }
  async function refresh() {
    status.textContent = "Loading graph…";
    const valid = document.getElementById("valid").value + "T00:00:00Z";
    const effective = document.getElementById("system").value + "T23:59:59Z";
    try {
      const graph = await apiJson(`/api/graph?valid_as_of=${encodeURIComponent(valid)}&effective_as_of=${encodeURIComponent(effective)}`);
      draw(graph);
    } catch (error) { status.textContent = `Could not load graph: ${error.message}`; return; }
    try {
      const health = await apiJson("/api/health");
      document.getElementById("score").textContent = health.health_score;
      document.getElementById("health-status").textContent = `${health.status} · invariant checks`;
    } catch { document.getElementById("health-status").textContent = "Health check unavailable"; }
    try { document.getElementById("gaps").textContent = (await apiJson("/api/evidence-gaps")).length; } catch {}
    try { document.getElementById("conflicts").textContent = (await apiJson("/api/contradictions")).length; } catch {}
  }

  const search = document.getElementById("decision-search"), results = document.getElementById("search-results");
  search.addEventListener("input", () => {
    results.replaceChildren();
    const query = search.value.trim().toLocaleLowerCase();
    if (!query) return;
    const matches = graphNodes.filter(node => (node.labels || []).includes("Decision") &&
      (node.title || "").toLocaleLowerCase().includes(query)).slice(0, 8);
    for (const node of matches) {
      const button = document.createElement("button"); button.type = "button";
      button.textContent = `${node.id} · ${node.title}`;
      button.addEventListener("click", () => selectDecision(node.entity_id || node.id)); results.append(button);
    }
    if (!matches.length) { const empty = document.createElement("div"); empty.className = "muted"; empty.textContent = "No matching decisions"; results.append(empty); }
  });
  document.getElementById("refresh").addEventListener("click", refresh);
  document.getElementById("valid").addEventListener("change", refresh);
  document.getElementById("system").addEventListener("change", refresh);
  addEventListener("mousemove", event => {
    mouse.x = event.clientX / innerWidth * 2 - 1; mouse.y = -(event.clientY / innerHeight) * 2 + 1;
    ray.setFromCamera(mouse, camera); const hit = ray.intersectObjects(meshes)[0];
    if (!hit) { if (!document.getElementById("search-results").contains(event.target)) tip.style.display = "none"; return; }
    const node = hit.object.userData.node;
    if (!(node.labels || []).includes("Evidence")) return;
    tip.style.display = "block"; tip.style.left = `${Math.min(event.clientX + 16, innerWidth - 350)}px`;
    tip.style.top = `${Math.min(event.clientY + 16, innerHeight - 240)}px`; tip.replaceChildren();
    const title = document.createElement("strong"); title.textContent = node.title || node.id;
    const quote = document.createElement("div"); quote.className = "quote"; quote.textContent = `“${node.exact_quote || node.quote || ""}”`;
    const source = document.createElement("div"); source.className = "muted";
    source.textContent = `Characters ${node.char_start ?? node.span_start}–${node.char_end ?? node.span_end} · ${node.verification_status || "evidence"}`;
    tip.append(title, quote, source);
  });
  addEventListener("click", event => {
    if (event.target.closest(".panel")) return;
    ray.setFromCamera(mouse, camera); const hit = ray.intersectObjects(meshes)[0];
    if (hit && (hit.object.userData.node.labels || []).includes("Decision")) selectDecision(hit.object.userData.node.entity_id || hit.object.userData.node.id);
  });
  addEventListener("resize", () => {
    camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight);
  });
  const clock = new THREE.Clock();
  (function animate() {
    requestAnimationFrame(animate); const time = clock.getElapsedTime();
    particles.forEach(particle => particle.position.copy(particle.userData.start).lerp(particle.userData.end,
      (time * 0.23 + particle.userData.phase) % 1));
    controls.update(); renderer.render(scene, camera);
  })();
  refresh();
})();
