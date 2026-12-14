// Run in a tour page by cdp.mjs --run: how close to the walls can the walker get? Enters walk mode at the first spot, then from
// one start point pushes straight ahead in eight directions for 5 s each and reports where it was stopped (room metres).
// Compare two builds of the same room: the difference per direction is how much closer to the visible wall the walker gets.
const sleep = (ms) => new Promise((r) => setTimeout(r, ms)), v = window.viewer;
const b = document.getElementById('nm-hgo'); if (b) b.click();
try { v.selectAnnotation(0); } catch (e) {} await sleep(2500);
if (v.state.cameraMode !== 'walk') { try { v.toggleWalk(); } catch (e) {} await sleep(2500); }
const w = window.nammaWalk; if (!w || v.state.cameraMode !== 'walk') return { error: 'no walk mode', mode: v.state.cameraMode };
const cam = () => { const c = window.app.root.findComponents('camera')[0], p = c.entity.getPosition(), f = c.entity.forward; return { x: p.x, y: p.y, z: p.z, fx: f.x, fz: f.z }; };
const start = (typeof START !== 'undefined' && START) || [0.1, 0.1], y0 = cam().y, out = [];
for (let a = 0; a < 360; a += 45) {
  w._position.set(start[0], y0, start[1]); if (w._prevPosition) w._prevPosition.copy(w._position); if (w._velocity) w._velocity.set(0, 0, 0);
  w._targetAngles.y = a; if (w._angles) w._angles.y = a; w._targetAngles.x = 0; await sleep(500);
  const c0 = cam(); v.setMoveInput(0, 1); await sleep(5000); v.setMoveInput(0, 0); await sleep(400); const c1 = cam();
  out.push({ yaw: a, dir: [+c0.fx.toFixed(2), +c0.fz.toFixed(2)], from: [+c0.x.toFixed(2), +c0.z.toFixed(2)], to: [+c1.x.toFixed(2), +c1.z.toFixed(2)], went: +Math.hypot(c1.x - c0.x, c1.z - c0.z).toFixed(2) });
}
return { radius: w.capsuleRadius, eye: +(w.eyeHeight + (w.hoverHeight || 0)).toFixed(2), start, runs: out };
