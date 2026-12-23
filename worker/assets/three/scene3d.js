// ChessShortsEngine — Three.js cinematic 3D chess renderer (deterministic, frame-indexed).
// Python drives this page through Playwright: initScene(config) once, then renderFrame(i) per frame.
import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';

const W = 1080, H = 1920;
let C = null, FPS = 60;
let renderer, scene, camera, composer, bloom, grade;
let mats = {}, templates = {};
const pool = new Map();
let hlPlanes = [], shockRings = [], focusRing, checkGlow, accentLight, checkLight;
let sparks, sparkPos, sparkCol, dust, dustBase = [];
const arrowCache = new Map();
let arrowMain, arrowCheck;
let lastMoverPos = null;
const $ = (id) => document.getElementById(id);

// ---------- math helpers ----------
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const lerp = (a, b, t) => a + (b - a) * t;
const smooth = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };
const easeInOutCubic = (t) => { t = clamp(t, 0, 1); return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; };
const easeOutCubic = (t) => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
const easeOutBack = (t) => { t = clamp(t, 0, 1); const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2); };
function rng(seed) {
  let s = (seed * 2654435761) >>> 0 || 1;
  return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; };
}
const sqPos = (sq) => ({ x: (sq % 8) - 3.5, z: 3.5 - Math.floor(sq / 8) });
const col = (hex, mul = 1) => new THREE.Color(hex).multiplyScalar(mul);

// ---------- piece geometry (procedural Staunton set) ----------
function lathe(pts, seg = 44) { return new THREE.LatheGeometry(pts.map(([r, y]) => new THREE.Vector2(r, y)), seg); }
const BASE = [[0, 0], [0.34, 0], [0.348, 0.03], [0.34, 0.06], [0.29, 0.09], [0.29, 0.12]];

function buildTemplates() {
  const T = {};
  T.p = [
    { g: lathe([...BASE.map(([r, y]) => [r * 0.9, y]), [0.2, 0.15], [0.135, 0.24], [0.1, 0.36], [0.16, 0.385], [0.16, 0.415], [0.09, 0.43], [0, 0.43]]) },
    { g: new THREE.SphereGeometry(0.135, 32, 20), p: [0, 0.54, 0] },
  ];
  T.r = [{ g: lathe([...BASE, [0.23, 0.16], [0.2, 0.44], [0.265, 0.47], [0.265, 0.64], [0.17, 0.64], [0.17, 0.6], [0, 0.6]]) }];
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2;
    T.r.push({ g: new THREE.BoxGeometry(0.075, 0.09, 0.11), p: [Math.cos(a) * 0.218, 0.685, Math.sin(a) * 0.218], r: [0, -a, 0] });
  }
  T.b = [
    { g: lathe([...BASE, [0.22, 0.16], [0.13, 0.42], [0.2, 0.45], [0.2, 0.485], [0.11, 0.505], [0.15, 0.56], [0.175, 0.64], [0.15, 0.72], [0.09, 0.79], [0.03, 0.815], [0, 0.815]]) },
    { g: new THREE.SphereGeometry(0.047, 16, 12), p: [0, 0.855, 0] },
  ];
  T.q = [
    { g: lathe([[0, 0], [0.37, 0], [0.378, 0.03], [0.37, 0.06], [0.31, 0.09], [0.31, 0.12], [0.23, 0.17], [0.14, 0.5], [0.22, 0.54], [0.22, 0.575], [0.13, 0.6], [0.17, 0.72], [0.235, 0.85], [0.16, 0.86], [0.1, 0.9], [0, 0.91]]) },
    { g: new THREE.SphereGeometry(0.066, 20, 14), p: [0, 0.97, 0] },
  ];
  for (let i = 0; i < 9; i++) {
    const a = (i / 9) * Math.PI * 2;
    T.q.push({ g: new THREE.SphereGeometry(0.04, 12, 10), p: [Math.cos(a) * 0.22, 0.875, Math.sin(a) * 0.22] });
  }
  T.k = [
    { g: lathe([[0, 0], [0.38, 0], [0.388, 0.03], [0.38, 0.06], [0.32, 0.09], [0.32, 0.12], [0.24, 0.17], [0.15, 0.56], [0.23, 0.6], [0.23, 0.635], [0.14, 0.66], [0.18, 0.8], [0.21, 0.9], [0.12, 0.95], [0, 0.96]]) },
    { g: new THREE.BoxGeometry(0.075, 0.27, 0.075), p: [0, 1.085, 0] },
    { g: new THREE.BoxGeometry(0.21, 0.075, 0.075), p: [0, 1.11, 0] },
  ];
  const s = new THREE.Shape();
  s.moveTo(0.22, 0);
  s.splineThru([[0.19, 0.12], [0.12, 0.22], [0.24, 0.31], [0.315, 0.4], [0.305, 0.48], [0.2, 0.56], [0.11, 0.66], [0.045, 0.755], [-0.03, 0.66], [-0.15, 0.585], [-0.23, 0.4], [-0.21, 0.2], [-0.2, 0]].map(([x, y]) => new THREE.Vector2(x, y)));
  s.closePath();
  const head = new THREE.ExtrudeGeometry(s, { depth: 0.2, bevelEnabled: true, bevelThickness: 0.05, bevelSize: 0.035, bevelSegments: 4, curveSegments: 10 });
  head.translate(0, 0, -0.1);
  T.n = [{ g: lathe([...BASE, [0.25, 0.17], [0.23, 0.2], [0, 0.2]]) }, { g: head, p: [0, 0.17, 0] }];
  return T;
}

function instantiate(sym) {
  const type = sym.toLowerCase();
  const white = sym !== type;
  const outer = new THREE.Group();
  const inner = new THREE.Group();
  outer.add(inner);
  const mat = white ? mats.white : mats.black;
  for (const part of templates[type]) {
    const m = new THREE.Mesh(part.g, mat);
    if (part.p) m.position.set(...part.p);
    if (part.r) m.rotation.set(...part.r);
    m.castShadow = true;
    m.receiveShadow = true;
    inner.add(m);
  }
  if (type === 'n') inner.rotation.y = white ? Math.PI / 2 : -Math.PI / 2;
  outer.visible = false;
  scene.add(outer);
  return outer;
}
function getPiece(key, sym) {
  const k = `${key}:${sym}`;
  let o = pool.get(k);
  if (!o) { o = instantiate(sym); pool.set(k, o); }
  return o;
}

// ---------- scene construction ----------
function radialTexture(inner = 'rgba(255,255,255,1)', outer = 'rgba(255,255,255,0)') {
  const c = document.createElement('canvas'); c.width = c.height = 128;
  const g = c.getContext('2d');
  const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grd.addColorStop(0, inner); grd.addColorStop(0.35, inner.replace(/[\d.]+\)$/, '0.55)')); grd.addColorStop(1, outer);
  g.fillStyle = grd; g.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

function buildScene() {
  const th = C.theme;
  scene = new THREE.Scene();
  scene.background = col(th.bg);
  scene.fog = new THREE.Fog(col(th.bg), 34, 70);

  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.28;

  // Backdrop dome with soft theme gradient + accent glow
  const dome = new THREE.Mesh(
    new THREE.SphereGeometry(90, 48, 24),
    new THREE.ShaderMaterial({
      side: THREE.BackSide, depthWrite: false, fog: false,
      uniforms: { cBg: { value: col(th.bg) }, cTop: { value: col(th.dark).multiplyScalar(0.35) }, cAcc: { value: col(th.accent).multiplyScalar(0.22) } },
      vertexShader: 'varying vec3 vP; void main(){ vP = normalize(position); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
      fragmentShader: 'uniform vec3 cBg; uniform vec3 cTop; uniform vec3 cAcc; varying vec3 vP; void main(){ float h = clamp(vP.y*1.4+0.15,0.0,1.0); vec3 c = mix(cBg, cTop, h); float g = pow(max(0.0, 1.0-length(vP.xz-vec2(0.0,-0.55))), 3.0); c += cAcc*g; gl_FragColor = vec4(c,1.0); }',
    }),
  );
  scene.add(dome);

  // Board squares (rich studio lacquer in the channel's alternate palette)
  const lightMat = new THREE.MeshPhysicalMaterial({ color: col(th.light, 0.82), roughness: 0.42, metalness: 0, clearcoat: 0.35, clearcoatRoughness: 0.28 });
  const darkMat = new THREE.MeshPhysicalMaterial({ color: col(th.dark, 0.95), roughness: 0.34, metalness: 0.05, clearcoat: 0.55, clearcoatRoughness: 0.22 });
  const sqGeo = new THREE.BoxGeometry(1, 0.12, 1);
  for (let r = 0; r < 8; r++) for (let f = 0; f < 8; f++) {
    const m = new THREE.Mesh(sqGeo, (f + r) % 2 === 1 ? lightMat : darkMat);
    m.position.set(f - 3.5, -0.06, 3.5 - r);
    m.receiveShadow = true;
    scene.add(m);
  }
  const frameCol = col(th.dark).multiplyScalar(0.32);
  const frame = new THREE.Mesh(new RoundedBoxGeometry(9.0, 0.42, 9.0, 5, 0.14),
    new THREE.MeshPhysicalMaterial({ color: frameCol, roughness: 0.26, metalness: 0.35, clearcoat: 1, clearcoatRoughness: 0.12 }));
  frame.position.y = -0.23; frame.receiveShadow = true; frame.castShadow = true;
  scene.add(frame);
  // Neon rim strips (bloom catches them)
  const neon = new THREE.MeshBasicMaterial({ color: col(th.accent, 2.4), toneMapped: true });
  for (const [w, d, x, z] of [[8.2, 0.035, 0, 4.1], [8.2, 0.035, 0, -4.1], [0.035, 8.2, 4.1, 0], [0.035, 8.2, -4.1, 0]]) {
    const strip = new THREE.Mesh(new THREE.BoxGeometry(w, 0.03, d), neon);
    strip.position.set(x, -0.005, z);
    scene.add(strip);
  }
  // File / rank coordinates on the frame
  addCoordinates(th);

  // Floor + under-glow
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(140, 140), new THREE.MeshStandardMaterial({ color: col(th.bg).multiplyScalar(0.8), roughness: 0.92 }));
  floor.rotation.x = -Math.PI / 2; floor.position.y = -0.46; floor.receiveShadow = true;
  scene.add(floor);
  const glow = new THREE.Mesh(new THREE.PlaneGeometry(22, 22), new THREE.MeshBasicMaterial({ map: radialTexture(), color: col(th.accent, 0.5), transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false }));
  glow.rotation.x = -Math.PI / 2; glow.position.y = -0.44;
  scene.add(glow);

  // Lights (balanced cinema key + colored rim so board never washes out)
  scene.add(new THREE.HemisphereLight(0xcfe0ff, 0x0a0d14, 0.34));
  const key = new THREE.DirectionalLight(0xfff4e6, 1.55);
  key.position.set(-6.5, 13, C.flip ? -6 : 6);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  Object.assign(key.shadow.camera, { left: -7, right: 7, top: 7, bottom: -7, near: 1, far: 40 });
  key.shadow.bias = -0.0004; key.shadow.normalBias = 0.025;
  scene.add(key);
  const rim = new THREE.DirectionalLight(col(th.accent2), 1.35);
  rim.position.set(4, 6, C.flip ? 11 : -11);
  scene.add(rim);
  const fill = new THREE.DirectionalLight(0x9fb7ff, 0.35);
  fill.position.set(8, 5, C.flip ? -3 : 3);
  scene.add(fill);
  accentLight = new THREE.PointLight(col(th.accent), 0, 7, 2);
  scene.add(accentLight);
  checkLight = new THREE.PointLight(0xff2a2a, 0, 6, 2);
  scene.add(checkLight);

  // Highlight planes: prev from/to, cur from/to
  const hlGeo = new THREE.PlaneGeometry(1, 1);
  for (let i = 0; i < 4; i++) {
    const p = new THREE.Mesh(hlGeo, new THREE.MeshBasicMaterial({ color: col(th.highlight, 1.15), transparent: true, opacity: 0, depthWrite: false }));
    p.rotation.x = -Math.PI / 2; p.visible = false; p.renderOrder = 2;
    scene.add(p); hlPlanes.push(p);
  }
  focusRing = new THREE.Mesh(new THREE.RingGeometry(0.42, 0.52, 64), new THREE.MeshBasicMaterial({ color: col('#FACC15', 2.2), transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
  focusRing.rotation.x = -Math.PI / 2; focusRing.visible = false;
  scene.add(focusRing);
  checkGlow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: radialTexture('rgba(255,40,40,1)', 'rgba(255,0,0,0)'), transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }));
  checkGlow.rotation.x = -Math.PI / 2; checkGlow.visible = false;
  scene.add(checkGlow);
  const ringGeo = new THREE.RingGeometry(0.34, 0.47, 72);
  for (let i = 0; i < 4; i++) {
    const r = new THREE.Mesh(ringGeo, new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
    r.rotation.x = -Math.PI / 2; r.visible = false;
    scene.add(r); shockRings.push(r);
  }

  // Spark particles
  const MAXS = 1200;
  const sg = new THREE.BufferGeometry();
  sparkPos = new Float32Array(MAXS * 3); sparkCol = new Float32Array(MAXS * 3);
  sg.setAttribute('position', new THREE.BufferAttribute(sparkPos, 3));
  sg.setAttribute('color', new THREE.BufferAttribute(sparkCol, 3));
  sparks = new THREE.Points(sg, new THREE.PointsMaterial({ size: 0.16, map: radialTexture(), vertexColors: true, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, sizeAttenuation: true }));
  sparks.frustumCulled = false;
  scene.add(sparks);

  // Ambient bokeh dust
  const ND = 240, r0 = rng(99);
  const dg = new THREE.BufferGeometry();
  const dp = new Float32Array(ND * 3);
  for (let i = 0; i < ND; i++) dustBase.push([lerp(-11, 11, r0()), lerp(0.4, 9, r0()), lerp(-11, 11, r0()), r0() * 6.28, 0.2 + r0() * 0.5]);
  dg.setAttribute('position', new THREE.BufferAttribute(dp, 3));
  dust = new THREE.Points(dg, new THREE.PointsMaterial({ size: 0.09, map: radialTexture(), color: col(th.accent2, 0.9), transparent: true, opacity: 0.55, blending: THREE.AdditiveBlending, depthWrite: false }));
  dust.frustumCulled = false;
  scene.add(dust);

  arrowMain = makeArrowMesh('#22C55E');
  arrowCheck = makeArrowMesh('#EF4444');
}

function addCoordinates(th) {
  const files = 'abcdefgh';
  const mk = (txt) => {
    const c = document.createElement('canvas'); c.width = c.height = 64;
    const g = c.getContext('2d'); g.fillStyle = 'rgba(255,255,255,0.75)'; g.font = 'bold 44px Segoe UI, Arial'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(txt, 32, 34);
    const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
    const m = new THREE.Mesh(new THREE.PlaneGeometry(0.3, 0.3), new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, color: col(th.light, 0.9) }));
    m.rotation.x = -Math.PI / 2;
    if (C.flip) m.rotation.z = Math.PI;
    return m;
  };
  for (let f = 0; f < 8; f++) { const m = mk(files[f]); m.position.set(f - 3.5, 0.0, C.flip ? -4.27 : 4.27); scene.add(m); }
  for (let r = 0; r < 8; r++) { const m = mk(String(r + 1)); m.position.set(C.flip ? 4.27 : -4.27, 0.0, 3.5 - r); scene.add(m); }
}

function makeArrowMesh(hex) {
  const m = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({ color: col(hex, 1.9), transparent: true, opacity: 0.88, depthWrite: false, side: THREE.DoubleSide }));
  m.renderOrder = 3; m.visible = false; scene.add(m);
  return m;
}
function arrowGeometry(from, to) {
  const key = `${from}-${to}`;
  if (arrowCache.has(key)) return arrowCache.get(key);
  const a = sqPos(from), b = sqPos(to);
  const L = Math.hypot(b.x - a.x, b.z - a.z);
  const sh = 0.075, hw = 0.27, hl = 0.42, s0 = 0.22, tip = L - 0.12;
  const s = new THREE.Shape();
  s.moveTo(s0, -sh); s.lineTo(tip - hl, -sh); s.lineTo(tip - hl, -hw); s.lineTo(tip, 0); s.lineTo(tip - hl, hw); s.lineTo(tip - hl, sh); s.lineTo(s0, sh); s.closePath();
  const g = new THREE.ShapeGeometry(s); g.rotateX(-Math.PI / 2);
  const res = { g, ang: Math.atan2(-(b.z - a.z), b.x - a.x), a };
  arrowCache.set(key, res);
  return res;
}
function showArrow(mesh, from, to, draw, alpha = 0.88) {
  if (from == null || to == null || draw <= 0.001) { mesh.visible = false; return; }
  const ag = arrowGeometry(from, to);
  mesh.geometry = ag.g;
  mesh.position.set(ag.a.x, 0.06, ag.a.z);
  mesh.rotation.set(0, ag.ang, 0);
  mesh.scale.set(Math.max(0.001, easeOutCubic(draw)), 1, 1);
  mesh.material.opacity = alpha * clamp(draw * 1.5, 0, 1);
  mesh.visible = true;
}

// ---------- timeline state ----------
function computeState(i) {
  const M = C.moves;
  if (i < C.introFrames || !M.length) return { phase: 'intro', k: -1, pieces: C.introPieces };
  const last = M[M.length - 1];
  if (i >= last.e) return { phase: 'end', k: M.length, pieces: C.finalPieces, te: (i - last.e) / FPS };
  let k = 0;
  for (let j = 0; j < M.length; j++) { if (i >= M[j].fs) k = j; else break; }
  const m = M[k];
  if (i < m.s) return { phase: 'freeze', k, m, pieces: m.pieces, fp: (i - m.fs) / Math.max(1, m.s - m.fs) };
  const p = clamp((i - m.s + 1) / Math.max(1, m.e - m.s), 0, 1);
  return { phase: 'move', k, m, pieces: m.pieces, p, landed: i >= m.e - 1 };
}
const landFrame = (m) => m.e - 1;

function squashFor(id, i, k) {
  const M = C.moves;
  for (let j = Math.min(k, M.length - 1); j >= Math.max(0, k - 2); j--) {
    const m = M[j];
    if (!m.movers.some((mv) => mv.id === id)) continue;
    const dt = (i - landFrame(m)) / FPS;
    if (dt >= 0 && dt < 0.16) { const s = Math.sin((Math.PI * dt) / 0.16); return [1 + 0.07 * s, 1 - 0.13 * s]; }
  }
  return [1, 1];
}

function placeStatic(o, sq, id, i, k) {
  const p = sqPos(sq);
  const [sxz, sy] = squashFor(id, i, k);
  o.visible = true;
  o.position.set(p.x, 0, p.z);
  o.rotation.set(0, 0, 0);
  o.scale.set(0.95 * sxz, 0.95 * sy, 0.95 * sxz);
}

function updatePieces(st, i) {
  for (const o of pool.values()) o.visible = false;
  const moving = new Set();
  if (st.phase === 'move') for (const mv of st.m.movers) moving.add(mv.id);
  const capId = st.phase === 'move' && st.m.cap && st.landed ? st.m.cap.id : -999;
  for (const [id, sym, sq] of st.pieces) {
    if (moving.has(id) || id === capId) continue;
    placeStatic(getPiece(id, sym), sq, id, i, st.k);
  }
  lastMoverPos = null;
  if (st.phase === 'move') for (const mv of st.m.movers) animateMover(st, mv);
  for (const m of C.moves) {
    if (!m.cap) continue;
    const dt = (i - landFrame(m)) / FPS;
    if (dt >= 0 && dt <= 0.95) drawDebris(m, dt);
  }
}

function animateMover(st, mv) {
  const m = st.m, a = sqPos(mv.from), b = sqPos(mv.to);
  const dx = b.x - a.x, dz = b.z - a.z, dist = Math.hypot(dx, dz) || 1;
  const slow = (m.e - m.s) / FPS >= 0.55;
  const e = slow ? easeInOutCubic(st.p) : 1 - Math.pow(1 - st.p, 3.2);
  const sym = st.landed && mv.promo ? mv.promo : mv.sym;
  const o = getPiece(mv.id, sym);
  const knight = mv.sym.toLowerCase() === 'n';
  const lift = (knight ? 0.85 + 0.08 * dist : 0.16 + 0.06 * dist) * (slow ? 1.35 : 1);
  const arc = Math.sin(Math.PI * e);
  const x = lerp(a.x, b.x, e), z = lerp(a.z, b.z, e), y = lift * arc;
  o.visible = true;
  o.position.set(x, y, z);
  const sc = 0.95 * (1 + 0.13 * arc);
  o.scale.set(sc, sc, sc);
  const lean = 0.24 * arc;
  o.rotation.set((dz / dist) * lean, 0, -(dx / dist) * lean);
  if (mv === m.movers[0]) lastMoverPos = { x, y, z };
}

function drawDebris(m, dt) {
  const c = m.cap, pos = sqPos(c.sq), a = sqPos(m.movers[0].from);
  let dx = pos.x - a.x, dz = pos.z - a.z;
  const L = Math.hypot(dx, dz) || 1; dx /= L; dz /= L;
  const r = rng(m.ply * 131 + 7);
  const side = (r() - 0.5) * 1.1;
  const sp = 3.3 + r() * 0.8;
  const vx = (dx - dz * side) * sp, vz = (dz + dx * side) * sp, vy = 5.4 + r() * 1.6;
  const o = getPiece('d' + c.id, c.sym);
  o.visible = true;
  o.position.set(pos.x + vx * dt, Math.max(0, vy * dt - 7 * dt * dt), pos.z + vz * dt);
  const dir = r() < 0.5 ? -1 : 1;
  o.rotation.set(dt * (7 + r() * 4), dt * 3 * dir, dt * (6 + r() * 5) * dir);
  const s = 0.95 * (dt < 0.6 ? 1 : Math.max(0.001, 1 - (dt - 0.6) / 0.35));
  o.scale.set(s, s, s);
}

// ---------- effects ----------
function kindColor(m) {
  if (m.cls === 'checkmate') return '#FFC83D';
  if (m.cls === 'blunder') return '#FF3B3B';
  if (m.cls === 'brilliant' || m.cls === 'great') return '#22D3EE';
  if (m.check) return '#FF4D6D';
  return C.theme.accent;
}
function impactStrength(m) {
  if (m.cls === 'checkmate') return 1.0;
  if (m.cls === 'blunder' && m.swing >= 300) return 0.75;
  if (m.cls === 'brilliant' || m.cls === 'great') return 0.6;
  if (m.cap || m.check) return 0.4;
  return 0;
}

function setHL(plane, sq, op) {
  if (sq == null || op <= 0.003) { plane.visible = false; return; }
  const p = sqPos(sq);
  plane.position.set(p.x, 0.004, p.z);
  plane.material.opacity = op;
  plane.visible = true;
}

function updateFX(st, i, t) {
  const M = C.moves;
  // last-move highlights with smooth crossfade
  const prev = st.phase === 'end' ? M[M.length - 1] : st.k > 0 ? M[st.k - 1] : null;
  if (st.phase === 'move') {
    const fadeIn = smooth(st.p * 1.5), fadeOut = 1 - smooth(st.p * 1.8);
    setHL(hlPlanes[0], prev ? prev.from : null, 0.5 * fadeOut);
    setHL(hlPlanes[1], prev ? prev.to : null, 0.5 * fadeOut);
    setHL(hlPlanes[2], st.m.from, 0.42 * fadeIn);
    setHL(hlPlanes[3], st.m.to, 0.58 * fadeIn);
  } else {
    setHL(hlPlanes[0], prev && st.phase !== 'intro' ? prev.from : null, 0.42);
    setHL(hlPlanes[1], prev && st.phase !== 'intro' ? prev.to : null, 0.58);
    setHL(hlPlanes[2], null, 0); setHL(hlPlanes[3], null, 0);
  }

  // puzzle focus ring (freeze + intro tease)
  let ringSq = null, ringA = 0;
  if (st.phase === 'freeze') { ringSq = st.m.focus; ringA = smooth(st.fp * 6); }
  if (st.phase === 'intro' && C.introFocus != null) { ringSq = C.introFocus; ringA = smooth(t * 3); }
  if (ringSq != null && ringA > 0) {
    const p = sqPos(ringSq), s = 1 + 0.14 * Math.sin(t * 10);
    focusRing.position.set(p.x, 0.02, p.z); focusRing.scale.set(s, s, s); focusRing.material.opacity = 0.95 * ringA; focusRing.visible = true;
  } else focusRing.visible = false;

  // check telegraph: red vignette under king + attacker arrow
  let chk = null, chkA = 0;
  if (st.phase === 'move' && st.m.check && st.p >= 0.55) { chk = st.m; chkA = smooth((st.p - 0.55) / 0.3); }
  else if (st.phase === 'end' && M.length && M[M.length - 1].check) { chk = M[M.length - 1]; chkA = 1; }
  else if (prev && prev.check && (st.phase === 'move' || st.phase === 'freeze')) {
    const dt = (i - prev.e) / FPS; if (dt < 0.4) { chk = prev; chkA = 1 - smooth(dt / 0.4); }
    if (st.phase === 'freeze') { chk = prev; chkA = 1; }
  }
  if (chk && chk.kingSq != null && chkA > 0) {
    const p = sqPos(chk.kingSq), pulse = 1.0 + 0.18 * Math.sin(t * 14);
    checkGlow.position.set(p.x, 0.012, p.z); checkGlow.scale.set(1.9 * pulse, 1.9 * pulse, 1);
    checkGlow.material.opacity = 0.85 * chkA; checkGlow.visible = true;
    checkLight.position.set(p.x, 1.3, p.z); checkLight.intensity = 10 * chkA * pulse;
    showArrow(arrowCheck, chk.checker, chk.kingSq, chkA, 0.8);
  } else { checkGlow.visible = false; checkLight.intensity = 0; arrowCheck.visible = false; }

  // tactical arrow (best move green / refutation red)
  if (st.phase === 'move' && st.m.arrow && st.p >= 0.3 && !(chk && chk === st.m)) {
    arrowMain.material.color.copy(col(st.m.arrow[2] === 'red' ? '#EF4444' : '#22C55E', 1.9));
    showArrow(arrowMain, st.m.arrow[0], st.m.arrow[1], smooth((st.p - 0.3) / 0.35));
  } else arrowMain.visible = false;

  // shockwave rings + accent light flash
  let ri = 0, flash = 0;
  for (let j = Math.max(0, st.k - 3); j <= Math.min(M.length - 1, Math.max(st.k, 0)); j++) {
    const m = M[j];
    const str = impactStrength(m);
    if (str <= 0) continue;
    const life = m.cls === 'checkmate' ? 0.9 : 0.5;
    const dt = (i - landFrame(m)) / FPS;
    if (dt < 0 || dt > life || ri >= shockRings.length) continue;
    const r = shockRings[ri++], p = sqPos(m.to), q = dt / life;
    const sc = 0.4 + (m.cls === 'checkmate' ? 5.0 : 2.6 * (0.6 + str)) * easeOutCubic(q);
    r.position.set(p.x, 0.03, p.z); r.scale.set(sc, sc, sc);
    r.material.color.copy(col(kindColor(m), 2.4)); r.material.opacity = (1 - q) * 0.95; r.visible = true;
    flash = Math.max(flash, str * Math.exp(-dt * 7));
  }
  for (; ri < shockRings.length; ri++) shockRings[ri].visible = false;
  if (lastMoverPos) accentLight.position.set(lastMoverPos.x, lastMoverPos.y + 1.4, lastMoverPos.z);
  else if (prev) { const p = sqPos(prev.to); accentLight.position.set(p.x, 1.4, p.z); }
  accentLight.intensity = 1.5 + 14 * flash;

  // spark bursts
  let n = 0;
  const MAXS = sparkPos.length / 3;
  for (const m of M) {
    const str = impactStrength(m);
    if (str <= 0) continue;
    const life = m.cls === 'checkmate' ? 1.5 : 0.75;
    const dt = (i - landFrame(m)) / FPS;
    if (dt < 0 || dt > life) continue;
    const count = m.cls === 'checkmate' ? 260 : Math.round(40 + 80 * str);
    const r = rng(m.ply * 977 + 13), o = sqPos(m.to), c = col(kindColor(m), 1.6), fade = 1 - dt / life;
    for (let s = 0; s < count && n < MAXS; s++) {
      const ang = r() * Math.PI * 2, spd = (m.cls === 'checkmate' ? 3 : 1.8) + r() * 3.5 * (0.5 + str), vy = 2 + r() * 5;
      const y = vy * dt - 4.9 * dt * dt;
      if (y < -0.02) { r(); continue; }
      sparkPos[n * 3] = o.x + Math.cos(ang) * spd * dt; sparkPos[n * 3 + 1] = 0.15 + y; sparkPos[n * 3 + 2] = o.z + Math.sin(ang) * spd * dt;
      const tw = 0.6 + 0.4 * r();
      sparkCol[n * 3] = c.r * fade * tw; sparkCol[n * 3 + 1] = c.g * fade * tw; sparkCol[n * 3 + 2] = c.b * fade * tw;
      n++;
    }
  }
  for (let s = n; s < MAXS; s++) { sparkPos[s * 3 + 1] = -50; }
  sparks.geometry.attributes.position.needsUpdate = true;
  sparks.geometry.attributes.color.needsUpdate = true;

  const dpos = dust.geometry.attributes.position.array;
  dustBase.forEach((d, idx) => {
    dpos[idx * 3] = d[0] + Math.sin(t * d[4] + d[3]) * 0.6;
    dpos[idx * 3 + 1] = d[1] + ((t * d[4] * 0.35) % 2.0) + Math.cos(t * 0.7 + d[3]) * 0.2;
    dpos[idx * 3 + 2] = d[2] + Math.cos(t * d[4] + d[3]) * 0.6;
  });
  dust.geometry.attributes.position.needsUpdate = true;
  return flash;
}

// ---------- camera choreography ----------
const KIND = {
  intro: { dist: 10.2, el: 0.40, pull: 0.85, az0: 0.85, orbit: -0.75, roll: 0.05 },
  freeze: { dist: 12.8, el: 0.66, pull: 0.6, az0: 0.2, orbit: 0.22, roll: 0 },
  blunder: { dist: 11.4, el: 0.52, pull: 0.78, az0: -0.28, orbit: 0.36, roll: -0.03 },
  brilliant: { dist: 11.4, el: 0.52, pull: 0.78, az0: 0.28, orbit: -0.36, roll: 0.03 },
  capture: { dist: 15.5, el: 0.8, pull: 0.4, az0: 0.1, orbit: 0.06, roll: 0 },
  mate: { dist: 9.6, el: 0.46, pull: 0.85, az0: 0.4, orbit: 0.6, roll: 0.04 },
  end: { dist: 17.5, el: 1.08, pull: 0.0, az0: 0.0, orbit: 0.4, roll: 0 },
};
function evWeight(ev, t) {
  const rIn = ev.rin ?? 0.35, rOut = ev.rout ?? 0.4;
  if (t < ev.t0 - rIn || t > ev.t1 + rOut) return 0;
  if (t < ev.t0) return smooth((t - (ev.t0 - rIn)) / rIn);
  if (t > ev.t1) return 1 - smooth((t - ev.t1) / rOut);
  return 1;
}
function topdownBlend(t) {
  if (C.mode !== 'hybrid') return 0;
  let b = 0;
  const E = 0.45;
  for (const [a, z] of C.windows) {
    if (t < a - 0.01 || t > z + 0.01) continue;
    if (a > 0.05) b = Math.max(b, 1 - smooth((t - a) / E));
    if (z < C.totalSec - 0.05) b = Math.max(b, smooth((t - (z - E)) / E));
  }
  return b;
}
function updateCamera(t, i, shakeExtra) {
  const cb = C.cam;
  let p = { tx: 0, tz: (C.flip ? -1 : 1) * cb.baseTz, dist: cb.baseDist, el: cb.baseEl + 0.015 * Math.sin(t * 0.33), az: 0.07 * Math.sin(t * 0.42), roll: 0 };
  let Wt = 0, top = 0; const acc = { tx: 0, tz: 0, dist: 0, el: 0, az: 0, roll: 0 };
  for (const ev of C.camEvents) {
    const w = evWeight(ev, t) * ev.str;
    if (w <= 0) continue;
    const K = KIND[ev.kind] || KIND.capture;
    const pr = clamp((t - ev.t0) / Math.max(0.3, ev.t1 - ev.t0), 0, 1);
    const f = ev.sq != null ? sqPos(ev.sq) : { x: 0, z: 0 };
    acc.tx += w * f.x * K.pull; acc.tz += w * f.z * K.pull;
    acc.dist += w * K.dist; acc.el += w * K.el;
    acc.az += w * (K.az0 + K.orbit * easeInOutCubic(pr)) * ev.dir;
    acc.roll += w * K.roll * ev.dir;
    Wt += w; top = Math.max(top, w);
  }
  if (Wt > 0) {
    const s = Math.min(1, top);
    p.tx = lerp(p.tx, acc.tx / Wt, s); p.tz = lerp(p.tz, acc.tz / Wt, s);
    p.dist = lerp(p.dist, acc.dist / Wt, s); p.el = lerp(p.el, acc.el / Wt, s);
    p.az += (acc.az / Wt) * s; p.roll = (acc.roll / Wt) * s;
  }
  const b = smooth(topdownBlend(t));
  if (b > 0) {
    const sgn = C.flip ? -1 : 1;
    p.tx = lerp(p.tx, -0.25 * sgn, b); p.tz = lerp(p.tz, 0.42 * sgn, b);
    p.dist = lerp(p.dist, cb.topDist, b); p.el = lerp(p.el, 1.553, b); p.az = lerp(p.az, 0, b); p.roll = lerp(p.roll, 0, b);
  }
  const az = p.az + (C.flip ? Math.PI : 0);
  const T = new THREE.Vector3(p.tx, 0, p.tz);
  camera.position.set(T.x + p.dist * Math.cos(p.el) * Math.sin(az), p.dist * Math.sin(p.el), T.z + p.dist * Math.cos(p.el) * Math.cos(az));
  camera.up.set(0, 1, 0);
  camera.lookAt(T);
  camera.rotateZ(p.roll);
  // impact shake
  let sx = 0, sy = 0;
  for (let j = 0; j < C.moves.length; j++) {
    const m = C.moves[j], str = impactStrength(m);
    if (str <= 0) continue;
    const dt = (i - landFrame(m)) / FPS;
    if (dt < 0 || dt > 0.35) continue;
    const amp = (m.cls === 'checkmate' ? 0.22 : 0.07 + 0.12 * str) * Math.exp(-dt * 16) * (p.dist / 18);
    sx += amp * Math.sin(dt * 95 + j); sy += amp * Math.cos(dt * 83 + j * 2);
  }
  sx += shakeExtra * Math.sin(t * 90); sy += shakeExtra * Math.cos(t * 77);
  camera.translateX(sx); camera.translateY(sy);
  camera.updateMatrixWorld();
  return b;
}

// ---------- overlays / motion graphics ----------
function show(el, op, transform = '') {
  if (op <= 0.003) { el.style.display = 'none'; return; }
  el.style.display = '';
  el.style.opacity = String(Math.min(1, op));
  el.style.transform = transform;
}
function projectSq(sq, yUp = 0.95, dx = 0.38, dz = -0.38) {
  const p = sqPos(sq);
  const flipS = C.flip ? -1 : 1;
  const v = new THREE.Vector3(p.x + dx * flipS, yUp, p.z + dz * flipS).project(camera);
  return { x: (v.x * 0.5 + 0.5) * W, y: (-v.y * 0.5 + 0.5) * H };
}
function evalAt(st) {
  const M = C.moves;
  if (st.phase === 'intro') return C.introEval;
  if (st.phase === 'end') return M[M.length - 1].ea;
  if (st.phase === 'freeze') return st.m.eb;
  return lerp(st.m.eb, st.m.ea, easeInOutCubic(st.p));
}
function materialFor(pieces) {
  const V = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
  let wv = 0, bv = 0;
  for (const [, sym] of pieces) { const v = V[sym.toLowerCase()]; if (sym === sym.toUpperCase()) wv += v; else bv += v; }
  return C.flip ? bv - wv : wv - bv;
}

function updateOverlay(st, i, t, b, flash) {
  const P = C.pack, hybrid = C.mode === 'hybrid';
  const introEnd = C.introFrames / FPS;
  const inIntro = st.phase === 'intro';
  // letterbox
  let lb = 0;
  if (hybrid) lb = 1 - b;
  else lb = inIntro ? 1 : 1 - smooth((t - introEnd) / 0.35);
  $('lbTop').style.transform = `translateY(${(-100 * (1 - lb)).toFixed(1)}%)`;
  $('lbBot').style.transform = `translateY(${(100 * (1 - lb)).toFixed(1)}%)`;
  $('lbTop').style.display = lb > 0.002 ? '' : 'none';
  $('lbBot').style.display = lb > 0.002 ? '' : 'none';

  const hud = hybrid ? 0 : inIntro ? 0 : smooth((t - introEnd) / 0.35);
  const hudEl = (hybrid ? 0 : 1) * (1 - 0.0);
  show($('pill'), hud * hudEl, `translateX(-50%) translateY(${(1 - hud) * -30}px)`);
  // kinetic hook title (pure: after intro; hybrid: inside top letterbox)
  const words = $('title').children;
  const tStart = hybrid ? 0 : introEnd;
  const tOp = hybrid ? lb : 1;
  if (!inIntro || hybrid) {
    $('title').style.display = '';
    $('title').style.opacity = String(tOp);
    for (let w = 0; w < words.length; w++) {
      const q = hybrid ? 1 : easeOutBack((t - tStart - w * 0.06) / 0.32);
      words[w].style.opacity = String(clamp(q, 0, 1));
      words[w].style.transform = `translateY(${((1 - q) * 46).toFixed(1)}px) scale(${(0.85 + 0.15 * clamp(q, 0, 1.1)).toFixed(3)})`;
    }
  } else $('title').style.display = 'none';

  // opening + genre chip
  const chipQ = !hybrid && !inIntro ? (t - introEnd) : -1;
  const chipOp = chipQ >= 0 && chipQ < 1.9 ? smooth(chipQ / 0.25) * (1 - smooth((chipQ - 1.6) / 0.3)) : 0;
  show($('chip'), chipOp, `translateX(-50%) scale(${(0.9 + 0.1 * smooth(chipQ / 0.25)).toFixed(3)})`);

  // story cue pill (spring pop)
  let story = null;
  if (st.phase === 'move' && st.m.story) story = st.m;
  if (story && chipOp < 0.05) {
    const q = st.p, el = $('story');
    if (el.dataset.txt !== story.story) { el.textContent = story.story; el.dataset.txt = story.story; }
    el.style.background = story.cls === 'blunder' ? '#EF4444' : (story.cls === 'brilliant' || story.cls === 'great' || story.cls === 'checkmate') ? '#10B981' : 'rgba(15,23,42,.88)';
    el.style.top = hybrid ? '270px' : '372px';
    show(el, smooth(q * 4), `translateX(-50%) scale(${easeOutBack(q * 2.2).toFixed(3)}) rotate(${(-2 + 2 * smooth(q * 3)).toFixed(2)}deg)`);
  } else $('story').style.display = 'none';

  // freeze puzzle: label + countdown ring
  if (st.phase === 'freeze') {
    const fl = $('freezeLabel');
    fl.style.top = hybrid ? '270px' : '372px';
    const pulse = 1 + 0.04 * Math.sin(t * 9);
    show(fl, smooth(st.fp * 8), `translateX(-50%) scale(${(easeOutBack(st.fp * 5) * pulse).toFixed(3)})`);
    const secs = (st.m.s - st.m.fs) / FPS, left = secs * (1 - st.fp);
    const n = Math.max(1, Math.ceil(left * (3 / secs)));
    $('countNum').textContent = String(n);
    $('ringArc').setAttribute('stroke-dashoffset', String((377 * st.fp).toFixed(1)));
    const frac = (left * (3 / secs)) % 1;
    $('countRing').style.top = hybrid ? '300px' : '520px';
    show($('countRing'), smooth(st.fp * 8), `scale(${(1 + 0.18 * Math.pow(frac, 6)).toFixed(3)})`);
  } else { $('freezeLabel').style.display = 'none'; $('countRing').style.display = 'none'; }

  // eval meter (user perspective)
  if (!hybrid) {
    const cp = evalAt(st) * (C.flip ? -1 : 1);
    const frac = 0.5 + 0.47 * Math.tanh(cp / 450);
    $('evalFill').style.width = `${(frac * 100).toFixed(2)}%`;
    const txt = Math.abs(cp) >= 1400 ? (cp > 0 ? 'M' : '-M') : `${cp >= 0 ? '+' : ''}${(cp / 100).toFixed(1)}`;
    $('evalTxt').textContent = txt;
    $('evalTxt').style.left = `${86 + frac * (900 - 172)}px`;
    $('evalTxt').style.color = cp >= 0 ? '#F8FAFC' : '#FCA5A5';
    const glow = st.phase === 'move' && st.m.swing >= 250 ? Math.sin(Math.PI * st.p) : 0;
    $('evalTrack').style.boxShadow = glow > 0.01 ? `0 0 ${Math.round(30 * glow)}px ${Math.round(8 * glow)}px #FF2A55` : 'none';
    $('evalTrack').style.borderColor = glow > 0.01 || st.m?.chaos ? '#FF2A55' : 'rgba(255,255,255,.25)';
    show($('evalWrap'), hud, `translateY(${(1 - hud) * -20}px)`);
    show($('oppCard'), hud, `translateX(${(1 - hud) * -60}px)`);
    show($('youCard'), hud, `translateX(${(1 - hud) * -60}px)`);
    const mv = st.phase === 'end' ? C.totalMoves : st.phase === 'intro' ? 0 : st.m.num;
    $('moveTxt').textContent = `MOVE ${mv}/${C.totalMoves}`;
    const mat = materialFor(st.pieces);
    $('matTxt').textContent = mat > 0 ? `+${mat}` : mat < 0 ? `${mat}` : '';
    show($('hudRight'), hud, `translateX(${(1 - hud) * 60}px)`);
  } else { for (const id of ['evalWrap', 'oppCard', 'youCard', 'hudRight']) $(id).style.display = 'none'; }

  // cold-open flash hook
  if (inIntro) {
    const q = t / Math.max(0.2, introEnd);
    const seq = P.flash_sequence;
    const fm = $('flashMain');
    let punch = easeOutBack(t / 0.22);
    if (seq && seq.length) {
      const idx = Math.min(seq.length - 1, Math.floor(q * seq.length * 1.05));
      const item = seq[idx];
      if (fm.dataset.txt !== item.text) { fm.textContent = item.text; fm.dataset.txt = item.text; fm.style.color = item.color || '#fff'; fm.style.fontSize = '150px'; }
      const lt = (q * seq.length * 1.05 - idx) / (seq.length * 1.05) * introEnd;
      punch = easeOutBack(lt / 0.16);
    } else if (fm.dataset.txt !== P.flash_main) { fm.textContent = P.flash_main; fm.dataset.txt = P.flash_main; }
    const jit = t < 0.3 ? (1 - t / 0.3) * 10 : 0;
    const out = 1 - smooth((t - (introEnd - 0.2)) / 0.2);
    show($('flashHook'), out, `translate(${(Math.sin(t * 80) * jit).toFixed(1)}px, ${(Math.cos(t * 70) * jit).toFixed(1)}px) scale(${(0.6 + 0.4 * punch).toFixed(3)})`);
    $('flashSub').style.opacity = String(smooth((t - 0.35) / 0.2));
    $('flashSub').style.transform = `scale(${easeOutBack((t - 0.35) / 0.3).toFixed(3)})`;
  } else $('flashHook').style.display = 'none';

  // move-quality badge (pop spring at destination corner)
  let bm = null;
  const M = C.moves;
  for (let j = Math.min(M.length - 1, st.k); j >= Math.max(0, st.k - 2); j--) {
    if (j < 0) break;
    const m = M[j];
    if (!m.badge || m.badge === '?!') continue;
    const dt = (i - landFrame(m)) / FPS;
    if (dt >= -0.08 && dt < 0.95) { bm = m; break; }
  }
  if (st.phase === 'end' && M.length && M[M.length - 1].badge) bm = M[M.length - 1];
  if (bm) {
    const dt = (i - landFrame(bm)) / FPS + 0.08;
    const BC = { '!!': '#06B6D4', '!': '#3B82F6', '?': '#F97316', '??': '#EF4444', '#': '#F59E0B' };
    const el = $('badge');
    if (el.dataset.txt !== bm.badge) { el.textContent = bm.badge; el.dataset.txt = bm.badge; }
    el.style.background = BC[bm.badge] || '#334155';
    const pt = projectSq(bm.to);
    const fadeOut = st.phase === 'end' ? 1 : 1 - smooth((dt - 0.85) / 0.15);
    show(el, fadeOut, `translate(${(pt.x - 42).toFixed(1)}px, ${(pt.y - 42).toFixed(1)}px) scale(${easeOutBack(dt / 0.25).toFixed(3)})`);
  } else $('badge').style.display = 'none';

  // roast sticker
  const rT = C.roastT;
  if (rT != null && t >= rT && t < rT + 2.2 && P.roast) {
    const q = t - rT;
    const el = $('roast');
    el.style.top = hybrid ? '1450px' : '1250px';
    show(el, 1 - smooth((q - 1.9) / 0.3), `translateX(-50%) rotate(-6deg) scale(${easeOutBack(q / 0.25).toFixed(3)})`);
  } else $('roast').style.display = 'none';

  // end: stamp + CTA
  if (st.phase === 'end') {
    const q = st.te;
    const sc = q < 0.22 ? lerp(2.6, 1, easeOutCubic(q / 0.22)) : 1 + 0.02 * Math.sin(q * 6);
    show($('stamp'), smooth(q / 0.1), `translateX(-50%) rotate(-7deg) scale(${sc.toFixed(3)})`);
    const cq = q - 0.45;
    $('cta').style.top = hybrid ? '1745px' : '1712px';
    show($('cta'), smooth(cq / 0.2), `translateX(-50%) scale(${(easeOutBack(cq / 0.3) * (1 + 0.035 * Math.sin(q * 8))).toFixed(3)})`);
  } else { $('stamp').style.display = 'none'; $('cta').style.display = 'none'; }

  // kinetic VO captions (3-word chunks, active word highlighted)
  const cap = $('caption');
  let capHTML = '';
  for (const c of C.captions) {
    if (t < c.t0 || t > c.t0 + c.dur + 0.15) continue;
    const words = c.text.split(/\s+/).filter(Boolean);
    const per = (c.dur * 0.95) / Math.max(1, words.length);
    const wi = clamp(Math.floor((t - c.t0) / per), 0, words.length - 1);
    const g0 = Math.floor(wi / 3) * 3;
    const chunk = words.slice(g0, g0 + 3);
    const lt = (t - c.t0 - wi * per) / per;
    capHTML = chunk.map((w, k) => {
      const cur = g0 + k === wi;
      const vis = g0 + k <= wi;
      const s = cur ? 1 + 0.12 * (1 - smooth(lt * 2)) : 1;
      return `<span class="cw${cur ? ' cur' : ''}" style="opacity:${vis ? 1 : 0.0};transform:scale(${s.toFixed(3)})">${w}</span>`;
    }).join(' ');
    break;
  }
  if (capHTML && !(st.phase === 'end' && st.te > 0.30)) {
    if (cap.dataset.html !== capHTML) { cap.innerHTML = capHTML; cap.dataset.html = capHTML; }
    cap.style.top = hybrid ? '1735px' : '1560px';
    cap.style.display = '';
  } else cap.style.display = 'none';

  show($('wm'), hybrid ? 0 : 1, '');
  $('progFill').style.width = `${((i / Math.max(1, C.totalFrames - 1)) * 100).toFixed(2)}%`;

  // white flash at hybrid cut points + stamp slam
  let wf = 0;
  if (hybrid) for (const [a, z] of C.windows) {
    if (a > 0.05 && t >= a && t < a + 0.16) wf = Math.max(wf, 0.75 * (1 - (t - a) / 0.16));
    if (z < C.totalSec - 0.05 && t > z - 0.1 && t <= z + 0.02) wf = Math.max(wf, 0.7 * smooth((t - (z - 0.1)) / 0.1));
  }
  if (st.phase === 'end' && st.te < 0.12) wf = Math.max(wf, 0.45 * (1 - st.te / 0.12));
  if (t < 0.1) wf = Math.max(wf, 0.8 * (1 - t / 0.1));
  $('white').style.opacity = String(wf);
  return wf;
}

// ---------- public API ----------
window.initScene = async (cfg) => {
  C = cfg; FPS = cfg.fps;
  const stage = $('stage');
  stage.style.setProperty('--accent', cfg.theme.accent);
  stage.style.setProperty('--accent2', cfg.theme.accent2);
  stage.style.setProperty('--bg', cfg.theme.bg);

  renderer = new THREE.WebGLRenderer({ canvas: $('gl'), antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(cfg.pixelRatio || 1);
  renderer.setSize(W, H, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.94;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  camera = new THREE.PerspectiveCamera(38, W / H, 0.1, 300);
  mats.white = new THREE.MeshPhysicalMaterial({ color: col('#F3ECE0'), roughness: 0.28, metalness: 0, clearcoat: 0.65, clearcoatRoughness: 0.16, sheen: 0.25, sheenColor: col('#ffffff') });
  mats.black = new THREE.MeshPhysicalMaterial({ color: col('#1B2029'), roughness: 0.22, metalness: 0.28, clearcoat: 0.9, clearcoatRoughness: 0.08 });
  templates = buildTemplates();
  buildScene();

  composer = new EffectComposer(renderer);
  composer.setPixelRatio(cfg.pixelRatio || 1);
  composer.setSize(W, H);
  composer.addPass(new RenderPass(scene, camera));
  bloom = new UnrealBloomPass(new THREE.Vector2(W / 2, H / 2), 0.26, 0.36, 1.18);
  composer.addPass(bloom);
  bloom.setSize(Math.round(W / 2), Math.round(H / 2));
  composer.addPass(new OutputPass());
  grade = new ShaderPass({
    uniforms: { tDiffuse: { value: null }, uTime: { value: 0 }, uAberr: { value: 0 }, uVig: { value: 0.55 }, uGrain: { value: 0.035 } },
    vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
    fragmentShader: `uniform sampler2D tDiffuse; uniform float uTime; uniform float uAberr; uniform float uVig; uniform float uGrain; varying vec2 vUv;
      void main(){ vec2 c = vUv - 0.5; vec3 col;
        if (uAberr > 0.0001) { vec2 off = c * uAberr; col = vec3(texture2D(tDiffuse, vUv + off).r, texture2D(tDiffuse, vUv).g, texture2D(tDiffuse, vUv - off).b); }
        else col = texture2D(tDiffuse, vUv).rgb;
        float v = smoothstep(0.92, 0.28, length(c * vec2(1.0, 0.72)));
        col *= mix(1.0, v, uVig);
        float n = fract(sin(dot(vUv * vec2(1080.0, 1920.0) + fract(uTime * 7.31) * 113.7, vec2(12.9898, 78.233))) * 43758.5453);
        col += (n - 0.5) * uGrain;
        gl_FragColor = vec4(col, 1.0); }`,
  });
  composer.addPass(grade);

  // static overlay text
  $('pill').textContent = cfg.pack.format_pill;
  $('title').innerHTML = cfg.pack.screen_title.split(/\s+/).map((w) => {
    const hl = w.startsWith('*') || w.endsWith('*');
    return `<span class="w${hl ? ' hl' : ''}">${w.replace(/\*/g, '')}</span>`;
  }).join('');
  $('chip').innerHTML = cfg.pack.chip_html;
  $('freezeLabel').textContent = cfg.pack.freeze_label || '';
  $('flashSub').textContent = cfg.pack.flash_sub || '';
  $('roast').textContent = cfg.pack.roast || '';
  $('stampTxt').textContent = cfg.pack.stamp || '';
  $('stamp').querySelector('.crown').textContent = cfg.pack.stamp_icon || '👑';
  $('cta').textContent = cfg.pack.cta || '';
  $('wm').textContent = cfg.handle || '';
  $('oppName').textContent = cfg.pack.opp_label;
  $('youName').textContent = cfg.pack.you_label;
  if (cfg.mode === 'hybrid') { $('title').style.fontSize = '50px'; $('title').style.top = '64px'; }
  const img = $('mascot');
  if (!img.complete) await new Promise((res) => { img.onload = res; img.onerror = res; });
  await document.fonts.ready;
  // warm-up render compiles all shaders
  for (const sym of 'PNBRQKpnbrqk') getPiece('warm', sym).visible = true;
  composer.render();
  for (const o of pool.values()) o.visible = false;
  return true;
};

window.renderFrame = (i) => {
  const t = i / FPS;
  const st = computeState(i);
  updatePieces(st, i);
  const flash = updateFX(st, i, t);
  let shakeExtra = 0;
  if (st.phase === 'end' && st.te < 0.3) shakeExtra = 0.12 * (1 - st.te / 0.3);
  if (st.phase === 'intro' && t < 0.3) shakeExtra = 0.1 * (1 - t / 0.3);
  const b = updateCamera(t, i, shakeExtra);
  updateOverlay(st, i, t, b, flash);
  grade.uniforms.uTime.value = t;
  grade.uniforms.uAberr.value = 0.012 * flash + (t < 0.35 ? 0.02 * (1 - t / 0.35) : 0) + (st.phase === 'end' && st.te < 0.3 ? 0.018 * (1 - st.te / 0.3) : 0);
  composer.render();
  return true;
};
window.sceneModuleLoaded = true;
