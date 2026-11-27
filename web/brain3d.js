// 3D BRAIN: a living neural point-cloud with every BRAIN doc as a skill node wired into it.
// Runs only in the browser (no Claude calls). Pauses itself when the BRAIN page is not shown.
import * as THREE from './vendor/three.module.min.js';

const PALETTE = ['#f5b800', '#5aa9ff', '#3ccf74', '#ff7ab6', '#b48cff', '#ff9a3c', '#4fe0d2', '#ff5a4e'];

function rand(seed) { let s = seed >>> 0 || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
function hashStr(t) { let h = 2166136261; for (const c of t) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; }

function dotTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const g = c.getContext('2d'); const r = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  r.addColorStop(0, 'rgba(255,255,255,1)'); r.addColorStop(0.25, 'rgba(255,255,255,.8)'); r.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = r; g.fillRect(0, 0, 64, 64);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

function labelSprite(text, color) {
  const c = document.createElement('canvas'); const g = c.getContext('2d');
  const fs = 40; g.font = `800 ${fs}px "Segoe UI", system-ui, sans-serif`;
  const w = Math.ceil(g.measureText(text).width) + 40; c.width = w; c.height = 64;
  g.font = `800 ${fs}px "Segoe UI", system-ui, sans-serif`;
  g.fillStyle = 'rgba(10,10,8,.78)'; g.strokeStyle = color; g.lineWidth = 3;
  g.beginPath(); g.roundRect(2, 4, w - 4, 56, 16); g.fill(); g.stroke();
  g.fillStyle = '#f4efe0'; g.textBaseline = 'middle'; g.fillText(text, 20, 33);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, transparent: true, depthWrite: false, depthTest: false }));
  const h = 0.2; s.scale.set(h * (w / 64), h, 1); s.renderOrder = 10; return s;
}

// Point on the brain surface for a unit direction (two hemispheres, folds, flat midline).
function brainPoint(dir, side, jitter = 0) {
  const cx = side * 0.6, rx = 0.68, ry = 0.95, rz = 1.38;
  const fold = 1 + 0.07 * Math.sin(10 * dir.y + 3 * Math.sin(6 * dir.z)) * Math.cos(8 * dir.z + 2 * Math.sin(5 * dir.x)) + jitter;
  let x = cx + dir.x * rx * fold, y = dir.y * ry * fold, z = dir.z * rz * fold;
  if (x * side < 0.05) x = side * (0.05 + Math.abs(x * side - 0.05) * 0.15); // medial wall
  if (y < -0.45) y = -0.45 + (y + 0.45) * 0.45; // flatter underside
  return new THREE.Vector3(x, y + 0.12, z);
}

export class Brain3D {
  constructor({ onPick } = {}) {
    this.onPick = onPick; this.docs = []; this.sel = null; this.hl = null;
    this.mouse = new THREE.Vector2(9, 9); this.hover = false; this.hoverNode = null;
    this.tilt = { x: 0, y: 0 }; this.spin = 0; this.energy = 1;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.canvas = this.renderer.domElement; this.canvas.className = 'brain3d';
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(38, 2, 0.1, 100); this.camera.position.set(0, 0.35, 6.4); this.camera.lookAt(0, 0, 0);
    this.root = new THREE.Group(); this.scene.add(this.root);
    this.tex = dotTexture(); this.clock = new THREE.Clock();
    this.buildBrain(); this.skills = new THREE.Group(); this.root.add(this.skills);
    this.ray = new THREE.Raycaster();
    this.bindEvents();
  }

  // ---------------------------------------------------------------- brain body
  buildBrain() {
    const R = rand(7), pts = [], cols = [], phase = [], size = [];
    const gold = new THREE.Color('#f5b800'), warm = new THREE.Color('#ffd34d'), cool = new THREE.Color('#ff9a3c');
    const push = (v, c, s) => { pts.push(v.x, v.y, v.z); cols.push(c.r, c.g, c.b); phase.push(R() * 6.283); size.push(s); };
    const dir = new THREE.Vector3();
    this.surface = [];
    for (let i = 0; i < 4200; i++) {
      const side = i % 2 ? 1 : -1;
      dir.set(R() * 2 - 1, R() * 2 - 1, R() * 2 - 1); if (dir.lengthSq() > 1 || dir.lengthSq() < 0.01) { i--; continue; }
      dir.normalize(); const p = brainPoint(dir, side, (R() - 0.5) * 0.03);
      this.surface.push(p); push(p, gold.clone().lerp(R() < 0.5 ? warm : cool, R() * 0.7), 0.9 + R() * 0.8);
    }
    for (let i = 0; i < 700; i++) { // cerebellum
      dir.set(R() * 2 - 1, R() * 2 - 1, R() * 2 - 1); if (dir.lengthSq() > 1 || dir.lengthSq() < 0.01) { i--; continue; } dir.normalize();
      const f = 1 + 0.05 * Math.sin(22 * dir.y);
      const p = new THREE.Vector3(dir.x * 0.72 * f, -0.48 + dir.y * 0.3 * f, -0.95 + dir.z * 0.42 * f);
      if (p.y > -0.3 && p.z > -1.05) continue; push(p, cool.clone().lerp(gold, R()), 0.8 + R() * 0.5);
    }
    for (let i = 0; i < 260; i++) { // brain stem
      const a = R() * 6.283, h = R(); const p = new THREE.Vector3(Math.cos(a) * 0.16, -0.35 - h * 0.85, -0.45 - h * 0.25 + Math.sin(a) * 0.16);
      push(p, cool, 0.7 + R() * 0.4);
    }
    for (let i = 0; i < 900; i++) { // inner glow
      const side = R() < 0.5 ? 1 : -1; dir.set(R() * 2 - 1, R() * 2 - 1, R() * 2 - 1); if (dir.lengthSq() > 1) { i--; continue; }
      const k = 0.35 + R() * 0.5; const p = brainPoint(dir.clone().normalize(), side).multiplyScalar(k);
      push(p, warm.clone().multiplyScalar(0.6), 0.6 + R() * 0.6);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(cols, 3));
    g.setAttribute('phase', new THREE.Float32BufferAttribute(phase, 1));
    g.setAttribute('psize', new THREE.Float32BufferAttribute(size, 1));
    this.pointMat = new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, vertexColors: true,
      uniforms: { uTime: { value: 0 }, uPr: { value: this.renderer.getPixelRatio() }, uMap: { value: this.tex }, uEnergy: { value: 1 } },
      vertexShader: `attribute float phase; attribute float psize; uniform float uTime; uniform float uPr; uniform float uEnergy;
        varying vec3 vC; varying float vA;
        void main(){ vec4 mv = modelViewMatrix * vec4(position,1.0);
          float tw = 0.55 + 0.45 * sin(uTime * (1.2 + uEnergy) + phase);
          float wave = smoothstep(0.82, 1.0, sin(position.z * 2.6 + position.y * 1.4 - uTime * 1.6 * uEnergy));
          float wave2 = smoothstep(0.9, 1.0, sin(position.x * 3.1 - position.y * 2.0 + uTime * 1.1 * uEnergy + 1.7));
          vA = tw * 0.55 + wave * 0.9 + wave2 * 0.6; vC = color * (1.0 + wave * 0.8);
          gl_PointSize = psize * uPr * (1.0 + wave * 0.9) * (22.0 / -mv.z); gl_Position = projectionMatrix * mv; }`,
      fragmentShader: `uniform sampler2D uMap; varying vec3 vC; varying float vA;
        void main(){ vec4 t = texture2D(uMap, gl_PointCoord); gl_FragColor = vec4(vC, t.a * vA); }`,
    });
    this.root.add(new THREE.Points(g, this.pointMat));

    // synapses: short links between nearby surface points
    const S = this.surface, seg = []; this.edges = [];
    for (let i = 0; i < 1100; i++) {
      const a = S[Math.floor(R() * S.length)]; let best = null, bd = 0.09;
      for (let k = 0; k < 40; k++) { const b = S[Math.floor(R() * S.length)]; const d = a.distanceToSquared(b); if (d > 0.004 && d < bd) { bd = d; best = b; } }
      if (best) { seg.push(a.x, a.y, a.z, best.x, best.y, best.z); this.edges.push([a, best]); }
    }
    const lg = new THREE.BufferGeometry(); lg.setAttribute('position', new THREE.Float32BufferAttribute(seg, 3));
    this.synMat = new THREE.LineBasicMaterial({ color: '#f5b800', transparent: true, opacity: 0.13, blending: THREE.AdditiveBlending, depthWrite: false });
    this.root.add(new THREE.LineSegments(lg, this.synMat));

    // firing pulses travelling along synapses
    this.fire = Array.from({ length: 90 }, () => ({ e: this.edges[Math.floor(R() * this.edges.length)], t: R(), v: 0.6 + R() * 1.4 }));
    const fg = new THREE.BufferGeometry(); fg.setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(this.fire.length * 3), 3));
    this.firePts = new THREE.Points(fg, new THREE.PointsMaterial({ map: this.tex, size: 0.07, color: '#fff3c4', transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
    this.root.add(this.firePts);

    // core glow
    const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.tex, color: '#f5b800', transparent: true, opacity: 0.16, blending: THREE.AdditiveBlending, depthWrite: false }));
    glow.scale.set(4.6, 3.6, 1); this.glow = glow; this.root.add(glow);
  }

  // ---------------------------------------------------------------- skill nodes
  setDocs(docs, sel) {
    const key = docs.map((d) => d.id + '|' + d.title + '|' + d.group).join(',');
    if (key !== this.key) { this.key = key; this.docs = docs; this.buildSkills(); }
    this.select(sel);
  }

  groupColor(g) {
    this.gcol ||= {}; if (!this.gcol[g]) this.gcol[g] = PALETTE[Object.keys(this.gcol).length % PALETTE.length]; return this.gcol[g];
  }

  buildSkills() {
    for (const c of [...this.skills.children]) { c.traverse((o) => { o.geometry?.dispose(); if (o.material?.map && o.material.map !== this.tex) o.material.map.dispose(); o.material?.dispose(); }); this.skills.remove(c); }
    this.nodes = []; this.gcol = {};
    const n = this.docs.length; if (!n) return;
    const R = rand(hashStr(this.key));
    this.docs.forEach((d, i) => {
      const col = new THREE.Color(this.groupColor(d.group));
      const a = (i / n) * Math.PI * 2 + 0.3, y = (i % 3 - 1) * 0.75 + (R() - 0.5) * 0.3;
      const rad = 2.45 + (i % 2) * 0.35;
      const pos = new THREE.Vector3(Math.cos(a) * rad, y, Math.sin(a) * rad * 0.8);
      // anchor: brain surface point facing the node
      const dir = pos.clone().normalize(); let anchor = this.surface[0], best = -2;
      for (let k = 0; k < 400; k++) { const p = this.surface[Math.floor(R() * this.surface.length)]; const s = p.clone().normalize().dot(dir); if (s > best) { best = s; anchor = p; } }
      const mid = anchor.clone().lerp(pos, 0.5).multiplyScalar(1.25); mid.y += 0.25;
      const curve = new THREE.QuadraticBezierCurve3(anchor.clone(), mid, pos.clone());
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(40)),
        new THREE.LineBasicMaterial({ color: col, transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false }));
      const grp = new THREE.Group(); grp.add(line);
      const core = new THREE.Mesh(new THREE.SphereGeometry(0.07, 16, 12), new THREE.MeshBasicMaterial({ color: col }));
      core.position.copy(pos); grp.add(core);
      const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.tex, color: col, transparent: true, opacity: 0.7, blending: THREE.AdditiveBlending, depthWrite: false }));
      halo.position.copy(pos); halo.scale.setScalar(0.45); grp.add(halo);
      const hit = new THREE.Mesh(new THREE.SphereGeometry(0.22, 8, 6), new THREE.MeshBasicMaterial({ visible: false }));
      hit.position.copy(pos); hit.userData.id = d.id; grp.add(hit);
      const t = d.title.length > 24 ? d.title.slice(0, 23) + '…' : d.title;
      const label = labelSprite(t, '#' + col.getHexString()); label.position.copy(pos).add(new THREE.Vector3(0, 0.24, 0)); grp.add(label);
      const pulse = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.tex, color: col, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
      pulse.scale.setScalar(0.16); grp.add(pulse);
      this.skills.add(grp);
      this.nodes.push({ id: d.id, curve, line, core, halo, hit, label, pulse, t: R(), v: 0.18 + R() * 0.2, phase: R() * 6.28 });
    });
  }

  select(id) { this.sel = id; }
  highlight(id) { this.hl = id; }

  // ---------------------------------------------------------------- lifecycle
  mount(el) {
    if (this.canvas.parentNode !== el) el.prepend(this.canvas);
    this.host = el; this.resize();
    this.ro?.disconnect(); this.ro = new ResizeObserver(() => this.resize()); this.ro.observe(el);
    if (!this.running) { this.running = true; this.clock.getDelta(); requestAnimationFrame(() => this.loop()); }
  }
  resize() {
    if (!this.host) return; const w = this.host.clientWidth, h = this.host.clientHeight; if (!w || !h) return;
    this.renderer.setSize(w, h, false); this.camera.aspect = w / h;
    this.camera.position.z = w / h < 1.3 ? 8.4 : 6.4; this.camera.updateProjectionMatrix();
  }
  bindEvents() {
    const c = this.canvas;
    c.addEventListener('pointerdown', (e) => { this.drag = { x: e.clientX, moved: 0 }; c.setPointerCapture(e.pointerId); });
    c.addEventListener('pointerup', () => { setTimeout(() => { this.drag = null; }, 0); });
    c.addEventListener('pointermove', (e) => {
      if (this.drag) { const dx = e.clientX - this.drag.x; this.drag.x = e.clientX; this.drag.moved += Math.abs(dx); this.spin += dx * 0.008; }
      const r = c.getBoundingClientRect(); this.mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); this.hover = true; });
    c.addEventListener('pointerleave', () => { this.hover = false; this.mouse.set(9, 9); });
    c.addEventListener('click', () => { if (this.drag?.moved > 5) return; if (this.hoverNode) this.onPick?.(this.hoverNode); });
  }

  loop() {
    if (!this.canvas.isConnected || !this.canvas.offsetParent) { this.running = false; this.ro?.disconnect(); return; }
    requestAnimationFrame(() => this.loop());
    const dt = Math.min(this.clock.getDelta(), 0.05), t = this.clock.elapsedTime;

    // hover picking
    this.hoverNode = null;
    if (this.hover && this.nodes?.length) {
      this.ray.setFromCamera(this.mouse, this.camera);
      const hit = this.ray.intersectObjects(this.nodes.map((n) => n.hit))[0]; if (hit) this.hoverNode = hit.object.userData.id;
    }
    this.canvas.style.cursor = this.hoverNode ? 'pointer' : this.drag ? 'grabbing' : 'grab';

    // motion: always alive; hover tilts toward the cursor and speeds up the thinking
    this.energy += ((this.hover ? 1.9 : 1) - this.energy) * dt * 2;
    if (!this.hoverNode) this.spin += dt * 0.12 * (this.hover ? 0.5 : 1);
    const tx = this.hover ? -this.mouse.y * 0.28 : Math.sin(t * 0.3) * 0.05, ty = this.hover ? this.mouse.x * 0.45 : 0;
    this.tilt.x += (tx - this.tilt.x) * dt * 3; this.tilt.y += (ty - this.tilt.y) * dt * 3;
    this.root.rotation.set(0.12 + this.tilt.x, this.spin + this.tilt.y, 0);
    const breathe = 1 + Math.sin(t * 1.4) * 0.012 + (this.energy - 1) * 0.03;
    this.root.scale.setScalar(breathe); this.root.position.y = Math.sin(t * 0.8) * 0.05;
    this.pointMat.uniforms.uTime.value = t; this.pointMat.uniforms.uEnergy.value = this.energy;
    this.synMat.opacity = 0.1 + 0.05 * Math.sin(t * 2.1) + (this.energy - 1) * 0.06;
    this.glow.material.opacity = 0.13 + 0.05 * Math.sin(t * 1.4) + (this.energy - 1) * 0.06;

    // neurons firing
    const fp = this.firePts.geometry.attributes.position;
    this.fire.forEach((f, i) => {
      f.t += dt * f.v * this.energy;
      if (f.t >= 1) { f.t = 0; f.e = this.edges[Math.floor(Math.random() * this.edges.length)]; }
      const [a, b] = f.e; fp.setXYZ(i, a.x + (b.x - a.x) * f.t, a.y + (b.y - a.y) * f.t, a.z + (b.z - a.z) * f.t);
    });
    fp.needsUpdate = true;

    // skills: data flowing into the brain along each link
    for (const n of this.nodes || []) {
      const on = n.id === this.sel, hov = n.id === this.hoverNode || n.id === this.hl;
      n.t -= dt * n.v * this.energy * (on || hov ? 2.2 : 1); if (n.t < 0) n.t += 1;
      n.pulse.position.copy(n.curve.getPoint(n.t));
      n.pulse.material.opacity = Math.sin(n.t * Math.PI);
      const k = on ? 1.6 : hov ? 1.4 : 1, beat = 1 + Math.sin(t * 3 + n.phase) * 0.08;
      n.core.scale.setScalar(k * beat); n.halo.scale.setScalar(0.45 * k * beat * (on ? 1.4 : 1));
      n.line.material.opacity = on ? 0.95 : hov ? 0.75 : 0.3 + 0.08 * Math.sin(t * 2 + n.phase);
      n.label.material.opacity = on || hov ? 1 : 0.72;
      n.label.scale.y = 0.2 * (on || hov ? 1.15 : 1); n.label.scale.x = n.label.scale.y * (n.label.material.map.image.width / 64);
    }
    this.renderer.render(this.scene, this.camera);
  }
}
