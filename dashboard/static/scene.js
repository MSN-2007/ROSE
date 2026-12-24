// The 3D rose behind the dashboard. It opens, spins and shakes with what ROSE is doing and with your voice.
import * as T from "/static/vendor/three.js";

const GOLDEN = Math.PI * (3 - Math.sqrt(5));
// Petal layers from the bud outwards: how many, size, distance from the centre, height, tilt when closed and open,
// how far a petal wraps around the bud, and how much its lip rolls back.
const LAYERS = [
  { count: 4, size: 0.6, radius: 0.07, lift: 0.36, shut: -0.12, open: -0.08, cup: 3.4, curl: 0.04 },
  { count: 6, size: 0.74, radius: 0.15, lift: 0.27, shut: -0.12, open: 0, cup: 2.6, curl: 0.16 },
  { count: 8, size: 0.88, radius: 0.22, lift: 0.17, shut: -0.08, open: 0.16, cup: 2, curl: 0.34 },
  { count: 10, size: 1, radius: 0.27, lift: 0.07, shut: 0, open: 0.46, cup: 1.55, curl: 0.56 },
  { count: 12, size: 1.12, radius: 0.28, lift: -0.02, shut: 0.1, open: 0.84, cup: 1.2, curl: 0.8 },
  { count: 12, size: 1.18, radius: 0.26, lift: -0.1, shut: 0.2, open: 1.2, cup: 1, curl: 1 },
];
const BARS = 96;

// One petal: narrow at the base, wide near the top, cupped around the flower's axis, with a lip that rolls outwards.
function petal({ cup, curl }) {
  const across = 18, up = 20, at = [], colour = [], index = [];
  for (let j = 0; j <= up; j++) {
    const v = j / up;
    const width = 0.16 + 0.62 * Math.sin(Math.PI * Math.min(1, v * 0.62 + 0.04)) * (1 - Math.pow(v, 7) * 0.55);
    for (let i = 0; i <= across; i++) {
      const u = (i / across) * 2 - 1, a = u * width * cup;
      const lip = Math.pow(Math.max(0, v - 0.5) * 2, 2) * curl, ripple = Math.sin(u * 7) * 0.018 * v * v;
      const top = v - u * u * 0.13 * v * v;   // rounded top edge
      at.push(Math.sin(a) / cup, top - lip * 0.2, (Math.cos(a) - 1) / cup + v * (1 - v) * 0.3 + lip * 0.34 + ripple);
      const shade = 0.2 + 0.8 * Math.pow(v, 1.5);
      colour.push(shade, shade, shade);
    }
  }
  for (let j = 0; j < up; j++) for (let i = 0; i < across; i++) {
    const p = j * (across + 1) + i, q = p + across + 1;
    index.push(p, p + 1, q, p + 1, q + 1, q);
  }
  const g = new T.BufferGeometry();
  g.setAttribute("position", new T.BufferAttribute(new Float32Array(at), 3));
  g.setAttribute("color", new T.BufferAttribute(new Float32Array(colour), 3));
  g.setIndex(index);
  g.computeVertexNormals();
  return g;
}
function softDot() {
  const c = document.createElement("canvas"), x = c.getContext("2d");
  c.width = c.height = 128;
  const g = x.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, "rgba(255,255,255,1)"); g.addColorStop(0.25, "rgba(255,255,255,.45)"); g.addColorStop(1, "rgba(255,255,255,0)");
  x.fillStyle = g; x.fillRect(0, 0, 128, 128);
  return new T.CanvasTexture(c);
}
const damp = (from, to, speed, dt) => to + (from - to) * Math.exp(-speed * dt);

/** Draw the rose on `canvas`. `rose` is the live state: { state, open, level, place, slot }. Throws when WebGL is missing. */
export function start(canvas, rose, { still = false } = {}) {
  const gl = new T.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "high-performance" });
  gl.toneMapping = T.ACESFilmicToneMapping;
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(32, 1, 0.1, 50);
  camera.position.set(0, 0.5, 7.4);
  const room = new T.PMREMGenerator(gl);
  scene.environment = room.fromScene(new T.RoomEnvironment(), 0.04).texture;
  room.dispose();
  scene.environmentIntensity = 0.22;
  const key = new T.DirectionalLight(0xffe9dc, 1.9), rim = new T.DirectionalLight(0x7dffd8, 1.7), heart = new T.PointLight(0xff9a5c, 0.6, 2.4);
  key.position.set(2.5, 4, 4); rim.position.set(-4, 1.5, -3); heart.position.set(0, 0.5, 0);
  const stage = new T.Group(), flower = new T.Group();
  scene.add(key, rim, stage); stage.add(flower); flower.add(heart);

  const dummy = new T.Object3D();
  let number = 0;
  const layers = LAYERS.map((layer) => {
    const material = new T.MeshPhysicalMaterial({ vertexColors: true, side: T.DoubleSide, roughness: 0.62, sheen: 0.35, sheenRoughness: 0.4 });
    const mesh = new T.InstancedMesh(petal(layer), material, layer.count);
    mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
    mesh.frustumCulled = false;
    flower.add(mesh);
    return { ...layer, mesh, first: (number += layer.count) - layer.count };
  });

  // Pollen: drifts slowly, and swirls while ROSE is thinking.
  const COUNT = innerWidth < 760 ? 160 : 420, seed = new Float32Array(COUNT * 4), spots = new Float32Array(COUNT * 3);
  for (let i = 0; i < COUNT; i++) seed.set([Math.random() * 6.283, 1.3 + Math.pow(Math.random(), 1.6) * 3.4, (Math.random() - 0.5) * 4.6, 0.3 + Math.random()], i * 4);
  const dust = new T.BufferGeometry();
  dust.setAttribute("position", new T.BufferAttribute(spots, 3));
  const dot = softDot();
  const pollen = new T.Points(dust, new T.PointsMaterial({ map: dot, size: 0.055, transparent: true, depthWrite: false, blending: T.AdditiveBlending }));
  pollen.frustumCulled = false;
  const glow = new T.Sprite(new T.SpriteMaterial({ map: dot, transparent: true, depthWrite: false, opacity: 0.3 }));
  glow.scale.setScalar(7.5); glow.position.z = -1.6;
  stage.add(pollen, glow);

  // A ring of bars that follows the voice.
  const ring = new T.InstancedMesh(new T.CapsuleGeometry(0.012, 0.1, 3, 6), new T.MeshBasicMaterial({ transparent: true, depthWrite: false }), BARS);
  ring.frustumCulled = false;
  ring.instanceMatrix.setUsage(T.DynamicDrawUsage);
  const heights = new Float32Array(BARS);
  stage.add(ring);

  let light = false;
  function theme() {
    const css = getComputedStyle(document.documentElement), get = (n) => new T.Color(css.getPropertyValue(n).trim());
    light = css.colorScheme === "light";
    const petals = new T.Color(light ? "#c20f3d" : "#c70a35"), pollenColour = get("--pollen");
    layers.forEach((l, i) => { l.mesh.material.color.copy(petals).offsetHSL(-i * 0.003, 0, i * 0.008); l.mesh.material.sheenColor.set("#ff6f94"); });
    pollen.material.color.copy(pollenColour); ring.material.color.copy(pollenColour);
    pollen.material.blending = light ? T.NormalBlending : T.AdditiveBlending; pollen.material.needsUpdate = true;
    glow.material.color.copy(petals); glow.material.opacity = light ? 0.16 : 0.3;
  }
  theme();

  let ratio = Math.min(devicePixelRatio || 1, 1.75), slow = 0, wide = 1, frame = 0, last = 0, clock = 0, swirl = 0, open = 0.05, level = 0, lean = 0;
  const pointer = { x: 0, y: 0 }, tilt = { x: 0, y: 0 }, spot = { x: 0, y: 0.35, s: 1 };
  function resize() {
    const { clientWidth: w, clientHeight: h } = canvas;
    if (!w || !h) return;
    gl.setPixelRatio(ratio); gl.setSize(w, h, false);
    wide = w / h; camera.aspect = wide; camera.updateProjectionMatrix();
  }
  // Where the rose sits: centre stage on an empty chat, out of the way of text otherwise.
  function target() {
    const edge = Math.tan((camera.fov * Math.PI) / 360) * camera.position.z * wide;
    const slot = rose.place === "home" && rose.slot?.isConnected && rose.slot.getBoundingClientRect();
    if (slot?.height) {   // fill the space the page keeps free above the headline
      const box = canvas.getBoundingClientRect(), unit = (2 * edge) / wide / box.height;
      return { x: 0, y: camera.position.y + (box.top + box.height / 2 - slot.top - slot.height / 2) * unit, s: (Math.min(slot.height, box.width * 0.94) * unit) / 4 };
    }
    return { x: Math.max(edge - 0.75, 0), y: -0.15, s: 0.8 };
  }
  function draw(dt) {
    clock += dt;
    const ease = still ? 1e3 : 1, to = target();
    level = damp(level, Math.min(1, rose.level || 0), 14, dt);
    const talking = rose.state === "speaking" ? 0.35 + 0.3 * Math.sin(clock * 9) * Math.sin(clock * 3.7) : 0;
    const energy = Math.max(level, talking);
    open = damp(open, rose.open, 2.6 * ease, dt);
    for (const k of ["x", "y", "s"]) spot[k] = damp(spot[k], to[k], 3 * ease, dt);
    tilt.x = damp(tilt.x, pointer.y * 0.22, 4, dt); tilt.y = damp(tilt.y, pointer.x * 0.4, 4, dt);
    lean = damp(lean, rose.state === "thinking" ? 1.5 : 0.13, 2, dt);
    swirl += dt * lean;

    stage.position.set(spot.x, spot.y, 0); stage.scale.setScalar(spot.s);
    flower.rotation.set(0.78 + tilt.x, swirl * 0.6 + tilt.y, 0);
    flower.position.y = -0.42 + Math.sin(clock * 0.8) * 0.03;
    flower.scale.setScalar(1.3 + energy * 0.1);
    for (const l of layers) {
      for (let i = 0; i < l.count; i++) {
        const n = l.first + i, wave = Math.sin(clock * 1.1 + n * 1.7) * 0.02 + energy * Math.sin(clock * 16 + n) * 0.06;
        dummy.rotation.set(0, n * GOLDEN, 0, "YXZ"); dummy.position.set(0, l.lift, 0);
        dummy.translateZ(l.radius * (0.7 + open * 0.5));
        dummy.rotateX(l.shut + (l.open - l.shut) * open + wave);
        dummy.scale.setScalar(l.size * (0.96 + (n % 3) * 0.04));
        dummy.updateMatrix(); l.mesh.setMatrixAt(i, dummy.matrix);
      }
      l.mesh.instanceMatrix.needsUpdate = true;
    }
    heart.intensity = 0.5 + energy * 4;
    const loud = level > 0.02 || rose.state === "listening" || rose.state === "speaking";
    ring.material.opacity = damp(ring.material.opacity, loud ? 0.9 : 0, 4 * ease, dt);
    ring.visible = ring.material.opacity > 0.01;
    for (let i = 0; i < BARS; i++) {
      const a = (i / BARS) * Math.PI * 2, noise = 0.5 + 0.5 * Math.sin(i * 0.9 + clock * 6) * Math.sin(i * 0.37 - clock * 4.3);
      heights[i] = damp(heights[i], 0.35 + energy * 6 * noise, 16 * ease, dt);
      dummy.position.set(Math.cos(a) * 1.84, Math.sin(a) * 1.84, 0); dummy.rotation.set(0, 0, a - Math.PI / 2, "XYZ"); dummy.scale.set(1, heights[i], 1);
      dummy.updateMatrix(); ring.setMatrixAt(i, dummy.matrix);
    }
    ring.instanceMatrix.needsUpdate = true;
    ring.rotation.set(-0.25 + tilt.x, tilt.y * 0.6, swirl * 0.08);
    for (let i = 0; i < COUNT; i++) {
      const o = i * 4, a = seed[o] + (swirl * 0.5 + clock * 0.03) * seed[o + 3], r = seed[o + 1];
      spots[i * 3] = Math.cos(a) * r; spots[i * 3 + 1] = seed[o + 2] + Math.sin(clock * 0.4 * seed[o + 3] + seed[o]) * 0.25; spots[i * 3 + 2] = Math.sin(a) * r - 0.6;
    }
    dust.attributes.position.needsUpdate = true;
    gl.render(scene, camera);
  }
  function loop(now) {
    frame = requestAnimationFrame(loop);
    const dt = Math.min(0.05, (now - last) / 1000);
    // Drop the resolution when the computer can't keep up.
    if (last && now - last > 30) slow++; else slow = Math.max(0, slow - 0.5);
    if (slow > 45 && ratio > 0.75) { ratio = Math.max(0.75, ratio * 0.75); slow = 0; resize(); }
    last = now;
    draw(dt);
  }
  const run = (on) => { cancelAnimationFrame(frame); last = 0; if (on && !still) frame = requestAnimationFrame(loop); else if (on) draw(1); };
  const watch = new ResizeObserver(() => { resize(); if (still) draw(1); });
  watch.observe(canvas);
  addEventListener("pointermove", (e) => { if (!still) { pointer.x = (e.clientX / innerWidth) * 2 - 1; pointer.y = (e.clientY / innerHeight) * 2 - 1; } }, { passive: true });
  document.addEventListener("visibilitychange", () => run(!document.hidden));
  resize(); run(true);
  return { theme() { theme(); if (still) draw(1); }, refresh() { if (still) draw(1); }, show: run };
}
