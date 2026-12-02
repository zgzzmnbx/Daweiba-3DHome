const stepAngle = Math.PI / 4;
const angularSpeed = (Math.PI * 2) / 60;
const idleDelay = 8000;

// Work in unwrapped angles so manual steps and continuous slow rotation keep their direction.
export function createTurntable({ readAngle, setAngle, available, automatic, reducedMotion }) {
  let timer = 0;
  let frame = 0;
  let motion = null;

  function cancel() {
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    timer = frame = 0;
    motion = null;
  }

  function spin() {
    if (!available() || !automatic() || reducedMotion()) return;
    cancel();
    let last = performance.now();
    let angle = readAngle();
    motion = { manual: false, spinning: true, angle };
    function tick(now) {
      if (!available() || !automatic() || reducedMotion()) {
        cancel();
        return;
      }
      const dt = Math.min(0.1, Math.max(0, (now - last) / 1000));
      last = now;
      angle += angularSpeed * dt;
      motion.angle = angle;
      setAngle(angle);
      frame = requestAnimationFrame(tick);
    }
    frame = requestAnimationFrame(tick);
  }

  function wait(delay) {
    if (automatic() && available() && !reducedMotion()) {
      timer = setTimeout(spin, delay);
    }
  }

  function activity(keepManual = false) {
    if (keepManual && motion?.manual) return;
    cancel();
    wait(idleDelay);
  }

  function start() {
    cancel();
    if (automatic() && available() && !reducedMotion()) spin();
    else wait(idleDelay);
  }

  function turn(direction) {
    if (!available()) return;
    const previous = motion?.manual ? motion : null;
    const from = previous ? previous.angle : readAngle();
    const to = (previous ? previous.to : from) + direction * stepAngle;
    cancel();
    motion = { manual: true, angle: from, to };
    const startTime = performance.now();
    const duration = reducedMotion() ? 0 : 480;

    function advance(now) {
      const t = duration ? Math.min(1, (now - startTime) / duration) : 1;
      const ease = t * t * (3 - 2 * t);
      motion.angle = from + (to - from) * ease;
      setAngle(motion.angle);
      if (t < 1) {
        frame = requestAnimationFrame(advance);
      } else {
        motion = null;
        frame = 0;
        wait(idleDelay);
      }
    }
    if (duration) frame = requestAnimationFrame(advance);
    else advance(startTime);
  }

  return { activity, start, step: turn };
}
