---
name: build-3d-scene
description: Build a 3D scene, animation, game or website with Three.js. Use for 'three.js', 'threejs', 'three js', '3js', '3d scene', '3d website', '3d page', '3d game', '3d animation', 'webgl' or 'solar system'.
---

Call `write_3d_page` once with a path such as solar-system/index.html, a title, and code. The page, camera, light, mouse controls, resizing and animation loop are already there. You write only the JavaScript that adds things to the scene. Don't write HTML or imports.

These exist, so never declare them again: THREE, scene, camera, renderer, controls, sun (a directional light), updates, keys.

- updates is a list of functions called every frame: updates.push((time, delta) => { ... }), in seconds.
- keys is a Set of the keys held down, such as keys.has('ArrowLeft') or keys.has('w').
- score(text) replaces the words shown on the page.

Example:

```js
camera.position.set(0, 25, 45);
scene.add(new THREE.Mesh(new THREE.SphereGeometry(4, 48, 24), new THREE.MeshBasicMaterial({ color: 0xffcc44 })));
scene.add(new THREE.PointLight(0xffeebb, 800));
const planets = [
  { size: 0.8, distance: 8, speed: 1.2, color: 0xaa8866 },
  { size: 1.2, distance: 13, speed: 0.7, color: 0x4488ff },
];
for (const p of planets) {
  const orbit = new THREE.Group();
  const ball = new THREE.Mesh(new THREE.SphereGeometry(p.size, 32, 16), new THREE.MeshStandardMaterial({ color: p.color }));
  ball.position.x = p.distance;
  orbit.add(ball);
  scene.add(orbit);
  updates.push((time, delta) => { orbit.rotation.y += delta * p.speed; });
}
```

Rules:

- Every object needs a geometry, a material and scene.add. Use MeshStandardMaterial for lit things and MeshBasicMaterial for things that glow.
- Put the camera far enough away to see everything. Pick rich colours and give the scene detail: stars, a floor, motion.
- For many similar things, loop over a list. For thousands of dots, use THREE.Points with a BufferGeometry and a Float32BufferAttribute.
- No image files or models from the internet.

ROSE opens the page to test it. If the answer says it has an error, fix the code and call `write_3d_page` again with all of it. When it works, tell the user which file to open and that it needs internet.
