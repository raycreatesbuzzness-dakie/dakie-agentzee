// Dakie Agent-zee — 3D voxel office. Runs entirely in the browser (no Claude credits).
import * as THREE from './vendor/three.module.min.js';

const FLOOR_H = 40, FW = 45, FD = 30, AISLE_Z = 14, DOOR = { x: 40, z: -4 }, CAB_X = 54, CAB_Z = -4;
const FLOORS = [
  { n: 0, tag: 'GROUND', name: 'Waiting Area', color: '#7d8699' },
  { n: 1, tag: '2F', name: 'Lounge & Activity', color: '#e0902a' },
  { n: 2, tag: '3F', name: 'Team Meeting', color: '#3aa46a' },
  { n: 3, tag: '4F', name: 'Workstations + HR', color: '#1f8a83' },
  { n: 4, tag: '5F', name: "Manager's Office", color: '#24324f' },
];
// agent floor numbers from the server are "display floors" (2..5); scene floors are 0..4
const sceneFloor = (f) => Math.max(0, Math.min(4, (f | 0) - 1));

const matCache = new Map();
function mat(color, opts = {}) {
  const key = color + JSON.stringify(opts);
  if (!matCache.has(key)) matCache.set(key, new THREE.MeshStandardMaterial({ color, roughness: 0.85, metalness: 0, ...opts }));
  return matCache.get(key);
}
const geoCache = new Map();
function boxGeo(w, h, d) {
  const k = `${w}|${h}|${d}`;
  if (!geoCache.has(k)) geoCache.set(k, new THREE.BoxGeometry(w, h, d));
  return geoCache.get(k);
}
// box by min corner + size (voxel style)
function box(parent, x, y, z, w, h, d, color, opts) {
  const m = new THREE.Mesh(boxGeo(w, h, d), opts && opts.isMaterial ? opts : mat(color, opts));
  m.position.set(x + w / 2, y + h / 2, z + d / 2);
  m.castShadow = true; m.receiveShadow = true;
  parent.add(m);
  return m;
}
const shade = (hex, f) => { const c = new THREE.Color(hex); c.multiplyScalar(f); return '#' + c.getHexString(); };

// ------------------------------------------------------------------ characters
function buildCharacter(a) {
  const c = a.colors || {};
  const skin = c.skin || '#e9b48d', hair = c.hair || '#2a2a2a', shirt = c.shirt || '#f5b800',
    pants = c.pants || '#2d2f3a', shoes = c.shoes || '#222', acc = c.accent || '#f5b800';
  const root = new THREE.Group();          // world position + facing
  const bob = new THREE.Group(); root.add(bob); // bounce / sit offset
  const body = new THREE.Group(); bob.add(body);
  const mk = (pivot) => { const g = new THREE.Group(); g.position.set(...pivot); bob.add(g); return g; };
  const legL = mk([-2, 4, 0]), legR = mk([2, 4, 0]);
  const armL = mk([-5.5, 10, 0]), armR = mk([5.5, 10, 0]);
  // legs + shoes (relative to hip pivot at y=4)
  for (const [g, x] of [[legL, -1], [legR, -1]]) {
    box(g, x, -3, -1, 2, 3, 2, pants);
    box(g, x, -4, -1, 2, 1, 3, shoes);
  }
  // body
  box(body, -4, 4, -2, 8, 6, 4, shirt);
  if (a.id === 'dakie') { box(body, -1, 6, 1.9, 2, 4, 0.3, '#f4f4f4'); box(body, -0.5, 6, 2.1, 1, 3.5, 0.3, acc); box(body, 2, 8.5, 2, 0.8, 0.8, 0.3, '#f5b800'); }
  if (a.id === 'jannet') box(body, -3, 4, 1.9, 6, 5, 0.4, '#ffffff');
  if (a.id === 'edith') { box(body, -1.5, 6, 1.9, 0.4, 3, 0.3, '#fff'); box(body, 1.1, 6, 1.9, 0.4, 3, 0.3, '#fff'); }
  // arms (relative to shoulder pivot y=10)
  for (const g of [armL, armR]) {
    box(g, -1, -4, -1, 2, 4, 2, shirt);
    box(g, -1, -5, -1, 2, 1, 2, skin);
  }
  // neck + head
  box(body, -1, 10, -1, 2, 1, 2, skin);
  const head = new THREE.Group(); body.add(head);
  box(head, -6, 11, -5, 12, 11, 10, skin);
  box(head, -7, 14, -1, 1, 2, 2, skin); box(head, 6, 14, -1, 1, 2, 2, skin);
  const F = 5.0; // face plane z
  // eyes
  for (const ex of [-4, 1]) {
    box(head, ex, 14, F, 3, 3, 0.25, '#ffffff');
    box(head, ex === -4 ? -2 : 1, 14.5, F + 0.1, 1, 2, 0.25, '#151515');
  }
  box(head, -4, 18, F, 3, 1, 0.25, shade(hair, 1)); box(head, 1, 18, F, 3, 1, 0.25, shade(hair, 1));
  box(head, -1, 13, F, 2, 2, 1, shade(skin, 0.86));
  box(head, -2, 11.6, F, 4, 0.8, 0.25, a.id === 'poseo' ? '#c0283a' : '#5a2a22');
  box(head, -3, 12.2, F, 1, 0.8, 0.25, '#5a2a22'); box(head, 2, 12.2, F, 1, 0.8, 0.25, '#5a2a22');
  if (a.id === 'dakie') box(head, -1.5, 11.6, F + 0.1, 3, 0.6, 0.25, '#ffffff');
  if (a.gender === 'female') {
    box(head, -5, 12.5, F, 2, 1, 0.25, '#f29aa0'); box(head, 3, 12.5, F, 2, 1, 0.25, '#f29aa0');
    box(head, -5, 16.5, F, 1, 1, 0.25, '#151515'); box(head, 4, 16.5, F, 1, 1, 0.25, '#151515');
  }
  // hair shell
  box(head, -6.5, 21, -5.5, 13, 2, 11, hair);
  box(head, -6.5, 13, -5.5, 13, 8, 1, hair);
  box(head, -6.6, 16, -5.5, 1, 5, 8, hair); box(head, 5.6, 16, -5.5, 1, 5, 8, hair);
  box(head, -6.5, 19.5, 3.6, 13, 1.6, 1.6, hair);
  const hat = a.hat;
  if (hat === 'beanie') { box(head, -6.8, 20, -5.8, 13.6, 4, 11.6, acc); box(head, -1, 24, -1, 2, 1.5, 2, '#f7c948'); }
  if (hat === 'bandana') { box(head, -6.8, 20.5, -5.8, 13.6, 2.5, 11.6, acc);
    for (const dx of [-4, 0, 4]) box(head, dx, 21.5, 5.85, 1, 1, 0.2, '#ffffff');
    box(head, -2, 23, -4, 4, 3, 4, hair); }
  if (hat === 'ponytail') { box(head, -2, 18, -8, 4, 3, 3, hair); box(head, -1.5, 13, -9, 3, 6, 3, hair); box(head, -2.2, 18.5, -6.2, 4.4, 1.6, 1, '#ff5fa2');
    box(head, 5, 15, 3, 0.8, 5, 0.8, '#f7c948'); }
  if (hat === 'headphones') { box(head, -7.5, 13, -2, 1.6, 4, 4, acc); box(head, 5.9, 13, -2, 1.6, 4, 4, acc); box(head, -7, 22.5, -1, 14, 1, 2, '#222'); }
  if (hat === 'glasses' || a.id === 'kodah') {
    const fr = a.id === 'kodah' ? '#111111' : '#7a4a2a';
    for (const ex of [-4.5, 0.5]) { box(head, ex, 13.5, F + 0.2, 4, 0.6, 0.3, fr); box(head, ex, 16.9, F + 0.2, 4, 0.6, 0.3, fr);
      box(head, ex, 13.5, F + 0.2, 0.6, 4, 0.3, fr); box(head, ex + 3.4, 13.5, F + 0.2, 0.6, 4, 0.3, fr); }
    box(head, -0.5, 15.5, F + 0.2, 1, 0.6, 0.3, fr);
  }
  // props in the right hand
  const prop = new THREE.Group(); prop.position.set(0, -5, 1); armR.add(prop);
  const P = a.prop;
  if (P === 'clipboard') { box(prop, -0.5, -1, -0.5, 4, 5, 0.5, '#8a5a33'); box(prop, 0, -0.5, 0, 3, 4, 0.2, '#ffffff'); box(prop, 0.8, 1, 0.15, 1.6, 1, 0.2, '#2fb84f'); }
  if (P === 'magnifier') { box(prop, 0, -3, -0.5, 1, 4, 1, '#6b4a2a'); box(prop, -1.5, 1, -0.5, 4, 4, 1, '#d8a520'); box(prop, -0.7, 1.8, -0.4, 2.4, 2.4, 1.1, '#bfe6ff'); }
  if (P === 'clapper') { box(prop, -0.5, -1, -0.5, 5, 4, 1, '#151515'); box(prop, -0.5, 3, -0.5, 5, 1, 1, '#ffffff'); }
  if (P === 'phone') { box(prop, -0.5, -1, -0.5, 2.5, 4, 0.6, '#151515'); box(prop, -0.2, -0.6, 0.1, 1.9, 3.2, 0.2, '#5ab0ff'); }
  if (P === 'laptop') { box(prop, -1, -1, -0.5, 5, 3.5, 0.6, '#c9ccd2'); box(prop, -0.6, -0.6, 0.1, 4.2, 2.7, 0.2, '#1f8a83'); }
  if (P === 'broom') { box(prop, 0, -8, -0.5, 1, 13, 1, '#8a5a33'); box(prop, -1.5, -11, -1, 4, 3, 2, '#e8b92e'); }
  root.scale.setScalar(0.92);
  root.userData = { bob, body, legL, legR, armL, armR, prop, head };
  root.traverse((o) => { o.userData.agentId = a.id; });
  return root;
}

function avatarFallback(a) { return a; }

// ------------------------------------------------------------------ office building
function addTree(parent, x, z, s = 1) {
  const g = new THREE.Group(); g.position.set(x, 0, z); g.scale.setScalar(s); parent.add(g);
  box(g, -1.5, 0, -1.5, 3, 9, 3, '#7a4f2b');
  box(g, -7, 9, -7, 14, 7, 14, '#4f9a3b'); box(g, -5, 16, -5, 10, 6, 10, '#5fae45'); box(g, -3, 22, -3, 6, 4, 6, '#73c050');
  return g;
}
function plant(p, x, y, z) { box(p, x, y, z, 3, 3, 3, '#b86a3c'); box(p, x - 0.5, y + 3, z - 0.5, 4, 4, 4, '#4f9a3b'); box(p, x + 0.5, y + 7, z + 0.5, 2, 2, 2, '#6cbf4a'); }
function desk(p, x, y, z, screen = '#2a6fb0') {
  box(p, x, y + 9, z, 16, 1.2, 8, '#a8794a'); box(p, x + 0.5, y, z + 0.5, 1.2, 9, 1.2, '#7a5634'); box(p, x + 14.3, y, z + 0.5, 1.2, 9, 1.2, '#7a5634');
  box(p, x + 0.5, y, z + 6.3, 1.2, 9, 1.2, '#7a5634'); box(p, x + 14.3, y, z + 6.3, 1.2, 9, 1.2, '#7a5634');
  box(p, x + 4, y + 10.2, z + 1, 8, 6, 1, '#1d1d22'); box(p, x + 4.6, y + 10.8, z + 1.6, 6.8, 4.8, 0.3, screen, { emissive: screen, emissiveIntensity: 0.35 });
  box(p, x + 7.2, y + 10.2, z + 2, 1.6, 0.8, 1.6, '#333'); box(p, x + 4, y + 10.2, z + 4, 6, 0.4, 2, '#e8e8e8');
}
function chair(p, x, y, z, color = '#3b5aa8', back = true) {
  box(p, x, y + 5, z, 6, 1.2, 6, color); box(p, x + 2.4, y, z + 2.4, 1.2, 5, 1.2, '#333');
  if (back) box(p, x, y + 6, z + 5, 6, 6, 1.2, color);
}

function buildBuilding(scene) {
  const B = new THREE.Group(); scene.add(B);
  const floors = [];
  const windowsMat = mat('#bfe6ff', { emissive: '#ffd27a', emissiveIntensity: 0 });
  const lampMats = [];
  for (const f of FLOORS) {
    const g = new THREE.Group(); g.position.y = f.n * FLOOR_H; B.add(g); floors.push(g);
    const y0 = 0;
    // slab + floor surface
    box(g, -FW - 1, -2, -FD - 1, FW * 2 + 2, 2, FD * 2 + 2, '#d9cdb8');
    const floorColor = ['#d9d2c4', '#c9b089', '#c79b68', '#d8d0c0', '#c8d1dc'][f.n];
    box(g, -FW, 0, -FD, FW * 2, 0.4, FD * 2, floorColor);
    // back wall with windows
    box(g, -FW, 0, -FD - 1, FW * 2, FLOOR_H - 2, 1, '#f4eee4');
    for (let i = 0; i < 4; i++) {
      const wx = -36 + i * 20;
      const w = box(g, wx, 14, -FD - 0.6, 12, 14, 0.4, '#bfe6ff', windowsMat); w.userData.window = true;
      for (let k = 0; k < 4; k++) box(g, wx, 16 + k * 3.3, -FD - 0.3, 12, 0.6, 0.3, '#ffffff');
    }
    // left wall
    box(g, -FW - 1, 0, -FD, 1, FLOOR_H - 2, FD * 2, '#9ed2c6');
    // ceiling lamp strip
    const lm = mat('#fff6d8', { emissive: '#ffe2a0', emissiveIntensity: 0.2 }); lampMats.push(lm);
    box(g, -30, FLOOR_H - 3, -12, 60, 0.6, 3, '#fff6d8', lm);
    // front edge railing (low, keeps the cutaway readable)
    box(g, -FW, 0, FD - 0.6, FW * 2, 1.2, 0.6, '#e9e1d2');
    furnish(g, f.n);
  }
  // roof
  const roof = new THREE.Group(); roof.position.y = 5 * FLOOR_H; B.add(roof);
  box(roof, -FW - 2, -2, -FD - 2, FW * 2 + 4, 3, FD * 2 + 4, '#cfc3ae');
  box(roof, -20, 1, -18, 14, 6, 10, '#bdb3a3'); box(roof, 10, 1, -10, 8, 4, 8, '#9aa3ad');
  // elevator shaft (glass) + cab
  const shaft = new THREE.Group(); B.add(shaft);
  box(shaft, 46, 0, -15, 16, 5 * FLOOR_H, 1, '#8b95a3');
  box(shaft, 46, 0, -15, 1, 5 * FLOOR_H, 21, '#8b95a3'); box(shaft, 61, 0, -15, 1, 5 * FLOOR_H, 21, '#8b95a3');
  const glass = new THREE.MeshStandardMaterial({ color: '#cfe9ff', transparent: true, opacity: 0.22, roughness: 0.1 });
  const gm = new THREE.Mesh(boxGeo(15, 5 * FLOOR_H, 0.4), glass); gm.position.set(54, 2.5 * FLOOR_H, 6); shaft.add(gm);
  for (let i = 0; i <= 5; i++) box(shaft, 46, i * FLOOR_H - 1, -15, 16, 1, 21, '#6f7a88');
  for (let i = 0; i < 5; i++) box(shaft, 45, i * FLOOR_H, -10, 1.5, 30, 12, '#e8e2d8');      // door frames
  const cab = new THREE.Group(); B.add(cab);
  box(cab, 47.5, 0, -14, 13, 1, 19, '#9aa3ad'); box(cab, 47.5, 0, -14, 13, 29, 1, '#f06a52');
  box(cab, 59.5, 0, -14, 1, 29, 19, '#d65a45'); box(cab, 47.5, 28, -14, 13, 1, 19, '#9aa3ad');
  return { B, floors, cab, roof, windowsMat, lampMats };
}

function furnish(g, n) {
  if (n === 0) {          // waiting area
    box(g, -38, 0, -24, 22, 5, 9, '#2f56a8'); box(g, -38, 5, -24, 22, 6, 3, '#2a4c95'); box(g, -38, 5, -24, 3, 3, 9, '#2a4c95');
    box(g, -12, 0, -8, 10, 4, 7, '#6b4a2a');
    box(g, 8, 0, -24, 26, 10, 7, '#e8e2d8'); box(g, 8, 10, -24, 26, 1, 7, '#1f8a83');
    box(g, 12, 18, -30, 18, 7, 1, '#ffffff'); for (let i = 0; i < 5; i++) box(g, 13 + i * 3.4, 19.5, -29.4, 2.6, 4, 0.4, ['#e05a4a', '#3a7bd5', '#f5b800', '#3aa46a', '#8a4fd0'][i]);
    box(g, 26, 0, 20, 10, 22, 2, '#7a4f2b');                  // entrance door
    box(g, 14, 0, 4, 4, 13, 4, '#f5b800');                    // info stand
    plant(g, -42, 0, 8); plant(g, 36, 0, -26); plant(g, -4, 0, -26);
  }
  if (n === 1) {          // lounge & activity (+ Kodah's dev corner)
    box(g, -40, 0, -26, 24, 5, 9, '#d4553a'); box(g, -40, 5, -26, 24, 7, 3, '#bf4a31'); box(g, -40, 5, -26, 3, 3, 9, '#bf4a31'); box(g, -19, 5, -26, 3, 3, 9, '#bf4a31');
    box(g, -36, 0, -12, 14, 4, 7, '#5a3a22'); box(g, -33, 4, -10, 3, 1, 2, '#ffffff');
    box(g, -10, 7, -20, 20, 1, 11, '#2f8f4b'); box(g, -0.2, 8, -20, 0.4, 2, 11, '#ffffff');
    for (const [x, z] of [[-9, -19], [8, -19], [-9, -11], [8, -11]]) box(g, x, 0, z, 1, 7, 1, '#333');
    box(g, 16, 0, -28, 8, 18, 6, '#6a3fb5'); box(g, 17, 10, -22.2, 6, 5, 0.4, '#5ab0ff', { emissive: '#5ab0ff', emissiveIntensity: 0.6 }); box(g, 17, 7, -22.4, 6, 1.5, 1, '#222');
    box(g, 28, 0, -28, 8, 12, 6, '#555c66'); box(g, 29, 12, -27, 6, 4, 4, '#3a3a3a');   // coffee machine
    box(g, 30, 0, -12, 10, 3, 10, '#3a7bd5');                                           // beanbag
    desk(g, -40, 0, 4, '#1f8a83'); chair(g, -36, 0, 13, '#1f8a83');                     // Kodah's dev desk
    plant(g, 40, 0, -28); plant(g, -44, 0, 20);
  }
  if (n === 2) {          // team meeting
    box(g, -26, 8, -18, 44, 1.5, 16, '#a8794a');
    for (const x of [-24, -2, 16]) for (const z of [-17, -4]) box(g, x, 0, z, 1.5, 8, 1.5, '#7a5634');
    for (let i = 0; i < 4; i++) { chair(g, -22 + i * 11, 0, -26, '#3aa46a', false); chair(g, -22 + i * 11, 0, 0, '#3aa46a', false); }
    box(g, -12, 14, -30, 24, 14, 1, '#1d1d22'); box(g, -11, 15, -29.4, 22, 12, 0.3, '#3a7bd5', { emissive: '#3a7bd5', emissiveIntensity: 0.4 });
    box(g, -42, 10, -22, 1, 12, 16, '#ffffff');                                            // whiteboard
    box(g, 30, 0, -28, 8, 16, 6, '#8a6a4a');                                               // broom closet
    plant(g, 40, 0, -26); plant(g, -42, 0, 16); plant(g, 22, 0, 16);
  }
  if (n === 3) {          // workstations + HR
    const screens = ['#3f8f5b', '#6a3fb5', '#d24c7a', '#f5b800'];
    for (let i = 0; i < 4; i++) { desk(g, -40 + i * 19, 0, -22, screens[i]); chair(g, -35 + i * 19, 0, -12, '#2b2f3a'); }
    box(g, 22, 0, 0, 1, 20, 22, '#e6dccb');                                                // HR partition
    desk(g, 26, 0, 4, '#9aa3ad'); chair(g, 31, 0, 14, '#d24c7a');
    box(g, 38, 0, -4, 6, 14, 6, '#d46a8c'); box(g, -44, 0, 6, 6, 18, 8, '#8a6a4a');
    box(g, 40, 22, -29.6, 6, 8, 0.3, '#ffffff'); box(g, 26, 26, -29.6, 10, 6, 0.3, '#f5b800');
    plant(g, -44, 0, 20); plant(g, 12, 0, 18);
  }
  if (n === 4) {          // manager's office
    box(g, -36, 0.4, -22, 50, 0.3, 36, '#3b5aa8');                                          // rug
    box(g, -18, 9, -22, 26, 1.6, 12, '#5a3a22'); box(g, -18, 0, -22, 2, 9, 12, '#4a2f1c'); box(g, 6, 0, -22, 2, 9, 12, '#4a2f1c');
    box(g, -10, 10.6, -21, 9, 6, 1, '#1d1d22'); box(g, -9.4, 11.2, -20.4, 7.8, 4.8, 0.3, '#f5b800', { emissive: '#f5b800', emissiveIntensity: 0.3 });
    chair(g, -9, 0, -32 + 2, '#24324f'); // boss chair behind desk (moved later)
    chair(g, -16, 0, -2, '#3b5aa8', true); chair(g, -2, 0, -2, '#3b5aa8', true);
    box(g, -44, 0, -28, 14, 26, 6, '#5a3a22'); for (let r = 0; r < 3; r++) for (let k = 0; k < 5; k++) box(g, -43 + k * 2.6, 4 + r * 8, -22.6, 2, 6, 0.6, ['#e05a4a', '#3a7bd5', '#f5b800', '#3aa46a', '#8a4fd0'][(r + k) % 5]);
    box(g, 16, 16, -30, 10, 10, 1, '#f5b800'); box(g, 17.5, 17.5, -29.4, 7, 7, 0.4, '#1d1d22');
    plant(g, 36, 0, -26); plant(g, -42, 0, 18); plant(g, 30, 0, 16);
  }
}

// ------------------------------------------------------------------ spots agents use
const SPOTS = {
  desk_dakie: { f: 4, x: -6, z: -27, face: 0, pose: 'type' },
  desk_lukie: { f: 3, x: -32, z: -9, face: Math.PI, pose: 'type' },
  desk_edith: { f: 3, x: -13, z: -9, face: Math.PI, pose: 'type' },
  desk_poseo: { f: 3, x: 6, z: -9, face: Math.PI, pose: 'type' },
  desk_spare: { f: 3, x: 25, z: -9, face: Math.PI, pose: 'type' },
  desk_kodah: { f: 1, x: -33, z: 16, face: Math.PI, pose: 'type' },
  desk_hr: { f: 3, x: 34, z: 17, face: Math.PI, pose: 'type' },
  sweep_3f: { f: 2, x: 0, z: 10, face: 0, pose: 'sweep', roam: true },
  couch: { f: 1, x: -30, z: -20, face: 0, pose: 'sit' },
  couch2: { f: 1, x: -24, z: -20, face: 0, pose: 'sit' },
  arcade: { f: 1, x: 20, z: -16, face: Math.PI, pose: 'stand' },
  pingpong: { f: 1, x: 0, z: -4, face: Math.PI, pose: 'play' },
  coffee: { f: 1, x: 32, z: -18, face: Math.PI, pose: 'stand' },
  beanbag: { f: 1, x: 35, z: -6, face: 0.4, pose: 'sit' },
  hr: { f: 3, x: 30, z: 18, face: 0.2, pose: 'stand' },
  lobby: { f: 0, x: -27, z: -11, face: 0, pose: 'sit' },
  reception: { f: 0, x: 20, z: -12, face: Math.PI, pose: 'stand' },
  dakie_visit: { f: 4, x: 12, z: 0, face: Math.PI, pose: 'stand' },
  dakie_visit2: { f: 4, x: -14, z: 4, face: Math.PI, pose: 'stand' },
};
const MEET = [-19, -8, 3, 14].flatMap((x) => [{ f: 2, x, z: -23, face: 0, pose: 'sit' }, { f: 2, x, z: 3, face: Math.PI, pose: 'sit' }]);
const LEISURE = ['couch', 'couch2', 'arcade', 'pingpong', 'coffee', 'beanbag', 'hr', 'lobby', 'reception'];

// ------------------------------------------------------------------ the Office class
export class Office {
  constructor(container, overlay, opts = {}) {
    this.el = container; this.ov = overlay; this.opts = opts;
    this.agents = new Map(); this.bubbles = []; this.mode3d = true; this.zoom = 1; this.focusFloor = null;
    this.showTags = true; this.showBubbles = true; this.follow = null; this.az = 0; this.night = false; this.dayMode = 'auto';
    this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    this.renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
    this.renderer.shadowMap.enabled = true; this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.appendChild(this.renderer.domElement);
    this.scene = new THREE.Scene();
    this.camera = new THREE.OrthographicCamera(-100, 100, 100, -100, -2000, 4000);
    this.hemi = new THREE.HemisphereLight('#ffffff', '#d8d4cc', 1.5); this.scene.add(this.hemi);
    this.sun = new THREE.DirectionalLight('#fff4e0', 1.6); this.sun.position.set(-160, 320, 240); this.sun.castShadow = true;
    Object.assign(this.sun.shadow.camera, { left: -260, right: 260, top: 300, bottom: -120, near: 10, far: 1200 });
    this.sun.shadow.mapSize.set(2048, 2048); this.scene.add(this.sun);
    this.fill = new THREE.DirectionalLight('#dfe8ff', 0.55); this.fill.position.set(300, 120, 100); this.scene.add(this.fill);
    this.buildWorld();
    this.ray = new THREE.Raycaster();
    this.labels = {}; this.floorLabels = [];
    this.elev = { y: 3 * FLOOR_H, target: 3 * FLOOR_H, queue: [], busy: null };
    this._bindInput();
    this.resize(); new ResizeObserver(() => this.resize()).observe(container);
    this.clock = new THREE.Clock();
    this._loop = this._loop.bind(this); requestAnimationFrame(this._loop);
    this.updateDayNight(); setInterval(() => this.updateDayNight(), 60_000);
  }

  buildWorld() {
    // ground with stripes (canvas texture)
    const cv = document.createElement('canvas'); cv.width = 512; cv.height = 512; const cx = cv.getContext('2d');
    for (let i = 0; i < 32; i++) { cx.fillStyle = i % 2 ? '#86b85a' : '#7aad4f'; cx.fillRect(0, i * 16, 512, 16); }
    const tex = new THREE.CanvasTexture(cv); tex.wrapS = tex.wrapT = THREE.RepeatWrapping; tex.repeat.set(4, 4); tex.colorSpace = THREE.SRGBColorSpace;
    this.groundMat = new THREE.MeshStandardMaterial({ map: tex, roughness: 1 });
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(1400, 1400), this.groundMat);
    ground.rotation.x = -Math.PI / 2; ground.position.y = -2.2; ground.receiveShadow = true; this.scene.add(ground);
    const plaza = new THREE.Group(); this.scene.add(plaza);
    box(plaza, -60, -2.2, -45, 140, 0.4, 100, '#d9d2c4'); box(plaza, 14, -2.2, 55, 24, 0.4, 120, '#d9d2c4');
    for (const [x, z, s] of [[-90, -10, 1], [-110, 60, 1.2], [-70, 90, 0.9], [100, 70, 1.1], [120, -20, 1], [-130, -70, 1.3], [80, 140, 1], [-30, 150, 1.2], [150, 40, 0.9], [-160, 30, 1]])
      addTree(this.scene, x, z, s);
    const b = buildBuilding(this.scene); Object.assign(this, b);
    // stars for the night shift
    const sg = new THREE.BufferGeometry(); const pts = [];
    for (let i = 0; i < 400; i++) pts.push((Math.random() - 0.5) * 2400, 300 + Math.random() * 900, -900 - Math.random() * 400);
    sg.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    this.stars = new THREE.Points(sg, new THREE.PointsMaterial({ color: '#ffffff', size: 2.2 })); this.scene.add(this.stars);
    this.nightLights = [];
    for (let f = 0; f < 5; f++) { const l = new THREE.PointLight('#ffd590', 0, 170, 1.2); l.position.set(0, f * FLOOR_H + 30, 0); this.scene.add(l); this.nightLights.push(l); }
  }

  // ---------------------------------------------------------- day / night (PH time)
  phHour() { return Number(new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Manila', hour: 'numeric', hour12: false }).format(new Date())) % 24; }
  updateDayNight() {
    const h = this.phHour();
    const night = this.dayMode === 'night' || (this.dayMode === 'auto' && (h < 6 || h >= 18));
    this.night = night;
    this.scene.background = new THREE.Color(night ? '#0e1426' : '#f3ead6');
    this.hemi.intensity = night ? 0.8 : 1.5; this.hemi.color.set(night ? '#8fa6ff' : '#ffffff');
    this.sun.intensity = night ? 0.25 : 1.6; this.sun.color.set(night ? '#9fb4ff' : '#fff4e0');
    this.fill.intensity = night ? 0.25 : 0.55;
    this.stars.visible = night;
    this.groundMat.color.set(night ? '#5a6f80' : '#ffffff');
    this.windowsMat.emissiveIntensity = night ? 0.9 : 0;
    for (const m of this.lampMats) m.emissiveIntensity = night ? 1.2 : 0.2;
    for (const l of this.nightLights) l.intensity = night ? 2.4 : 0;
    this.opts.onShift && this.opts.onShift(night ? 'night' : 'day');
  }
  setDayMode(m) { this.dayMode = m; this.updateDayNight(); }

  // ---------------------------------------------------------- camera
  resize() {
    const w = this.el.clientWidth || 800, h = this.el.clientHeight || 600;
    this.renderer.setSize(w, h); this.aspect = w / h; this._applyCam();
    this.renderer.render(this.scene, this.camera); // setSize clears the canvas; redraw now so panel dragging doesn't flicker
  }
  _applyCam() {
    const span = 128 / this.zoom;
    const c = this.camera;
    c.left = -span * this.aspect; c.right = span * this.aspect; c.top = span; c.bottom = -span; c.updateProjectionMatrix();
    let target = new THREE.Vector3(14, 96, 0);
    if (this.focusFloor !== null) target = new THREE.Vector3(5, this.focusFloor * FLOOR_H + 18, 0);
    if (this.follow && this.agents.get(this.follow)) { const p = this.agents.get(this.follow).obj.position; target = new THREE.Vector3(p.x, p.y + 14, p.z); }
    const dir = this.mode3d ? new THREE.Vector3(0.72 + this.az, 0.42, 1).normalize() : new THREE.Vector3(0.0001, 0.02, 1).normalize();
    c.position.copy(target).addScaledVector(dir, 900); c.lookAt(target);
    this.camTarget = target;
  }
  setMode3D(v) { this.mode3d = v; this._applyCam(); }
  setZoom(z) { this.zoom = Math.max(0.5, Math.min(4, z)); this._applyCam(); this.opts.onZoom && this.opts.onZoom(this.zoom); }
  showFloor(f) { // f: null = all, else 0..4
    this.focusFloor = f; this.follow = null;
    this.floors.forEach((g, i) => { g.visible = f === null || i <= f; });
    this.roof.visible = f === null;
    for (const a of this.agents.values()) a.obj.visible = f === null || a.floor <= f;
    if (f !== null && this.zoom < 1.6) this.zoom = 1.8; if (f === null) this.zoom = 1;
    this._applyCam(); this.opts.onZoom && this.opts.onZoom(this.zoom);
  }
  walkIn(id) { this.follow = this.follow === id ? null : id; if (this.follow) { this.zoom = 2.6; this.showFloor(null); this.follow = id; this.zoom = 2.6; } else this.zoom = 1; this._applyCam(); this.opts.onZoom && this.opts.onZoom(this.zoom); return !!this.follow; }
  home() { this.az = 0; this.follow = null; this.showFloor(null); this.setZoom(1); }
  snapshot() { this.renderer.render(this.scene, this.camera); return this.renderer.domElement.toDataURL('image/png'); }

  _bindInput() {
    const cv = this.renderer.domElement; let drag = null;
    cv.addEventListener('pointerdown', (e) => { drag = { x: e.clientX, az: this.az, moved: false }; });
    window.addEventListener('pointermove', (e) => { if (!drag) return; const dx = e.clientX - drag.x; if (Math.abs(dx) > 3) drag.moved = true; this.az = Math.max(-1.4, Math.min(0.9, drag.az - dx / 400)); this._applyCam(); });
    window.addEventListener('pointerup', (e) => { if (drag && !drag.moved && e.target === cv) this._pick(e); drag = null; });
    cv.addEventListener('wheel', (e) => { e.preventDefault(); this.setZoom(this.zoom * (e.deltaY > 0 ? 0.9 : 1.1)); }, { passive: false });
  }
  _pick(e) {
    const r = this.renderer.domElement.getBoundingClientRect();
    const m = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    this.ray.setFromCamera(m, this.camera);
    const objs = [...this.agents.values()].map((a) => a.obj);
    const hit = this.ray.intersectObjects(objs, true)[0];
    if (hit) this.opts.onPick && this.opts.onPick(hit.object.userData.agentId);
  }

  // ---------------------------------------------------------- agents
  sync(list) {
    const ids = new Set(list.map((a) => a.id));
    for (const [id, a] of this.agents) if (!ids.has(id)) { this.scene.remove(a.obj); a.tag.remove(); this.agents.delete(id); }
    let spare = 0;
    for (const a of list) {
      let s = this.agents.get(a.id);
      if (!s) {
        const obj = buildCharacter(a);
        const home = SPOTS['desk_' + a.id] ? 'desk_' + a.id : null;
        let homeSpot = home ? SPOTS[home] : null;
        if (!homeSpot) { // custom agents get spare desks / HR desk / dev corner
          const f = sceneFloor(a.floor || 4);
          homeSpot = [SPOTS.desk_spare, SPOTS.desk_hr][spare++ % 2];
          if (f !== 3) homeSpot = { f, x: -10 + spare * 12, z: 12, face: Math.PI, pose: 'stand' };
        }
        if (a.id === 'jannet') homeSpot = SPOTS.sweep_3f;
        obj.position.set(homeSpot.x, homeSpot.f * FLOOR_H + 0.4, homeSpot.z);
        this.scene.add(obj);
        const tag = document.createElement('div'); tag.className = 'oz-tag'; this.ov.appendChild(tag);
        tag.addEventListener('click', () => this.opts.onPick && this.opts.onPick(a.id));
        s = { id: a.id, obj, tag, floor: homeSpot.f, home: homeSpot, path: [], pose: homeSpot.pose, spot: homeSpot, info: a,
              status: 'idle', next: 0, phase: Math.random() * 10, moving: false, label: 'Ready', sweepT: 0 };
        this.agents.set(a.id, s);
        this._arrive(s);
      }
      s.info = a;
      this.setStatus(a.id, a.live || { status: 'idle', task: 'Ready' });
    }
  }

  setStatus(id, live) {
    const s = this.agents.get(id); if (!s) return;
    const prev = s.status; s.status = live.status; s.task = live.task || '';
    s.label = live.task || live.status;
    if (live.status === 'working' || live.status === 'error') this.goTo(s, s.home);
    else if (live.status === 'waiting') {
      if (live.visit === 'dakie' && id !== 'dakie' && !s.visited) { s.visited = true; this.goTo(s, SPOTS.dakie_visit, () => { setTimeout(() => this.goTo(s, s.home), 9000); }); }
      else this.goTo(s, s.home);
    } else if (live.status === 'meeting') {
      const idx = [...this.agents.keys()].indexOf(id) % MEET.length; this.goTo(s, MEET[idx]);
    } else if (live.status === 'idle' && prev !== 'idle') { s.next = 0; }
    if (live.status !== 'waiting') s.visited = false;
  }

  say(id, text) {
    if (!this.showBubbles) return;
    const s = this.agents.get(id); if (!s) return;
    const b = document.createElement('div'); b.className = 'oz-bubble'; b.textContent = text; this.ov.appendChild(b);
    const item = { s, el: b, until: performance.now() + 6000 };
    this.bubbles = this.bubbles.filter((x) => { if (x.s === s) { x.el.remove(); return false; } return true; });
    this.bubbles.push(item);
  }

  // --- movement
  goTo(s, spot, done) {
    if (!spot) return;
    if (s.spot === spot && !s.path.length) { done && done(); return; }
    const p = s.obj.position; const pts = [];
    const fy = (f) => f * FLOOR_H + 0.4;
    pts.push({ x: p.x, z: AISLE_Z, f: s.floor });
    if (spot.f !== s.floor) {
      pts.push({ x: DOOR.x, z: AISLE_Z, f: s.floor }, { x: DOOR.x, z: DOOR.z, f: s.floor }, { elev: true, from: s.floor, to: spot.f },
        { x: DOOR.x, z: DOOR.z, f: spot.f }, { x: DOOR.x, z: AISLE_Z, f: spot.f });
    }
    pts.push({ x: spot.x, z: AISLE_Z, f: spot.f }, { x: spot.x, z: spot.z, f: spot.f });
    s.path = pts; s.spot = spot; s.done = done; s.pose = 'walk'; s.moving = true; s.fy = fy;
  }
  _arrive(s) {
    const sp = s.spot; s.moving = false; s.pose = sp.pose; s.obj.rotation.y = sp.face || 0;
    s.obj.position.set(sp.x, sp.f * FLOOR_H + 0.4, sp.z); s.floor = sp.f;
    const d = s.done; s.done = null; d && d();
  }

  _step(s, dt) {
    if (!s.path.length) return;
    const wp = s.path[0]; const o = s.obj;
    if (wp.elev) {                      // ride the elevator
      const E = this.elev;
      if (E.busy && E.busy !== s) { o.position.set(DOOR.x - 3, wp.from * FLOOR_H + 0.4, DOOR.z + 4); s.pose = 'stand'; return; }
      if (!E.busy) { E.busy = s; E.stage = 'fetch'; E.target = wp.from * FLOOR_H; }
      if (E.stage === 'fetch') { s.pose = 'stand'; if (Math.abs(E.y - E.target) < 0.5) { E.stage = 'ride'; E.target = wp.to * FLOOR_H; E.t0 = E.y; } return; }
      if (E.stage === 'ride') {
        s.pose = 'stand'; s.riding = true; o.position.set(CAB_X, E.y + 1.4, CAB_Z); o.rotation.y = -Math.PI / 2;
        if (Math.abs(E.y - E.target) < 0.5) { E.busy = null; E.stage = null; s.riding = false; s.floor = wp.to; o.position.set(DOOR.x, wp.to * FLOOR_H + 0.4, DOOR.z); s.path.shift(); s.pose = 'walk'; }
        return;
      }
      return;
    }
    const ty = wp.f * FLOOR_H + 0.4; if (wp.f === s.floor) o.position.y = ty;
    const dx = wp.x - o.position.x, dz = wp.z - o.position.z; const dist = Math.hypot(dx, dz);
    const sp = 26 * dt;
    if (dist <= sp) { o.position.x = wp.x; o.position.z = wp.z; s.path.shift(); if (!s.path.length) this._arrive(s); }
    else { o.position.x += (dx / dist) * sp; o.position.z += (dz / dist) * sp; o.rotation.y = Math.atan2(dx, dz); }
  }

  _think(s, t) {
    if (s.moving) return;
    if (s.status === 'idle' && t > s.next) {
      s.next = t + 18 + Math.random() * 40;
      if (s.id === 'dakie') { this.goTo(s, Math.random() < 0.7 ? s.home : SPOTS[['coffee', 'hr', 'reception'][Math.floor(Math.random() * 3)]]); return; }
      if (s.id === 'jannet') { const f = Math.floor(Math.random() * 5); this.goTo(s, { f, x: -30 + Math.random() * 60, z: 4 + Math.random() * 10, face: Math.random() * 6, pose: 'sweep' }); return; }
      const r = Math.random();
      const busy = new Set([...this.agents.values()].filter((x) => x !== s).map((x) => x.spot));
      const options = LEISURE.map((k) => SPOTS[k]).filter((x) => !busy.has(x));
      this.goTo(s, r < 0.35 ? s.home : options[Math.floor(Math.random() * options.length)] || s.home);
    }
    if (s.status === 'working' && s.id === 'jannet' && t > s.next) {
      s.next = t + 12 + Math.random() * 12;
      this.goTo(s, { f: 2, x: -30 + Math.random() * 60, z: 4 + Math.random() * 10, face: Math.random() * 6, pose: 'sweep' });
    }
  }

  _animate(s, t, dt) {
    const u = s.obj.userData; const ph = t * 9 + s.phase;
    let legX = 0, armLX = 0, armRX = 0, bobY = 0, armZ = 0;
    const pose = s.pose;
    if (pose === 'walk') { legX = Math.sin(ph) * 0.6; armLX = -Math.sin(ph) * 0.5; armRX = Math.sin(ph) * 0.5; bobY = Math.abs(Math.sin(ph)) * 0.5; }
    else if (pose === 'type' || pose === 'sit') {
      bobY = -3.2; u.legL.rotation.x = u.legR.rotation.x = -Math.PI / 2;
      if (pose === 'type') { armLX = -1.3 + Math.sin(ph * 1.6) * 0.16; armRX = -1.3 - Math.sin(ph * 1.6) * 0.16; }
      else { armLX = armRX = -0.3; }
    } else if (pose === 'sweep') { armLX = -0.9; armRX = -0.9 + Math.sin(t * 4 + s.phase) * 0.3; u.body.rotation.y = Math.sin(t * 4 + s.phase) * 0.15; }
    else if (pose === 'play') { armRX = -1.2 + Math.sin(t * 6 + s.phase) * 0.5; bobY = Math.abs(Math.sin(t * 6)) * 0.3; }
    else { armLX = Math.sin(t * 1.3 + s.phase) * 0.05; armRX = -Math.sin(t * 1.3 + s.phase) * 0.05; }
    if (s.status === 'waiting' && !s.moving && s.spot && s.spot.f === 4 && s.id !== 'dakie') { armRX = -1.4; }
    if (s.wave && t < s.wave) { armZ = -2.2 + Math.sin(t * 12) * 0.4; }
    if (pose !== 'type' && pose !== 'sit') { u.legL.rotation.x = legX; u.legR.rotation.x = -legX; }
    u.armL.rotation.x = armLX; u.armR.rotation.x = armRX; u.armR.rotation.z = armZ;
    if (pose !== 'sweep') u.body.rotation.y *= 0.9;
    u.bob.position.y = bobY;
  }
  wave(id) { const s = this.agents.get(id); if (s) s.wave = this.clock.elapsedTime + 2.5; }

  counts() {
    let working = 0, moving = 0, rest = 0;
    for (const s of this.agents.values()) {
      if (s.moving) moving++; else if (s.status === 'idle' && s.pose !== 'sweep' && s.spot !== s.home) rest++; else working++;
    }
    return { working, moving, rest };
  }
  floorOf(id) { const s = this.agents.get(id); if (!s) return ''; if (s.riding || (s.path[0] && s.path[0].elev)) return 'LIFT'; return FLOORS[s.floor].tag === 'GROUND' ? 'G' : FLOORS[s.floor].tag; }
  stateOf(id) { const s = this.agents.get(id); if (!s) return 'idle'; if (s.moving) return 'moving'; if (s.status === 'idle' && s.pose !== 'sweep' && s.spot !== s.home) return 'break'; return s.status === 'error' ? 'error' : 'working'; }

  // ---------------------------------------------------------- frame
  _project(v) { const p = v.clone().project(this.camera); const w = this.el.clientWidth, h = this.el.clientHeight; return { x: (p.x + 1) / 2 * w, y: (1 - p.y) / 2 * h, vis: p.z < 1 }; }
  _loop() {
    requestAnimationFrame(this._loop);
    const dt = Math.min(0.25, this.clock.getDelta()); const t = this.clock.elapsedTime;
    // elevator easing
    const E = this.elev; const d = E.target - E.y; E.y += Math.sign(d) * Math.min(Math.abs(d), Math.max(6, Math.abs(d) * 2.2) * dt * 4);
    this.cab.position.y = E.y;
    for (const s of this.agents.values()) { this._step(s, dt); this._think(s, t); this._animate(s, t, dt); if (this.focusFloor !== null) s.obj.visible = s.floor <= this.focusFloor; }
    if (this.follow) this._applyCam();
    this.renderer.render(this.scene, this.camera);
    // HTML overlays
    const stateColor = { working: '#3ccf74', moving: '#f5b800', break: '#5aa9ff', error: '#ff5a4e' };
    for (const s of this.agents.values()) {
      const p = this._project(s.obj.position.clone().add(new THREE.Vector3(0, 27, 0)));
      const vis = this.showTags && s.obj.visible && p.vis;
      s.tag.style.display = vis ? 'flex' : 'none';
      if (vis) {
        s.tag.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -100%)`;
        const st = this.stateOf(s.id);
        const html = `<i style="background:${stateColor[st] || '#3ccf74'}"></i><b>${s.info.nickname || s.info.name}</b><span>${escapeHtml((s.moving ? (s.riding ? 'Riding the elevator' : 'Walking') : s.label) || '').slice(0, 28)}</span>`;
        if (s.tag._h !== html) { s.tag.innerHTML = html; s.tag._h = html; }
      }
    }
    const now = performance.now();
    this.bubbles = this.bubbles.filter((b) => {
      if (now > b.until) { b.el.remove(); return false; }
      const p = this._project(b.s.obj.position.clone().add(new THREE.Vector3(0, 36, 0)));
      b.el.style.display = b.s.obj.visible ? 'block' : 'none';
      b.el.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -100%)`;
      return true;
    });
    if (!this._fl) { this._fl = FLOORS.map((f) => { const e = document.createElement('div'); e.className = 'oz-floor'; e.innerHTML = `<b style="background:${f.color}">${f.tag}</b><span>${f.name}</span>`; this.ov.appendChild(e); return e; }); }
    FLOORS.forEach((f, i) => {
      const p = this._project(new THREE.Vector3(70, f.n * FLOOR_H + 22, -10));
      const show = this.mode3d && (this.focusFloor === null || i <= this.focusFloor) && !this.follow;
      this._fl[i].style.display = show ? 'block' : 'none';
      this._fl[i].style.transform = `translate(${p.x}px, ${p.y}px)`;
    });
    if (this.opts.onFrame && (!this._lf || now - this._lf > 500)) { this._lf = now; this.opts.onFrame(); }
  }
}

function escapeHtml(s) { return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
export { FLOORS, sceneFloor };
