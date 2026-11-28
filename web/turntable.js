const stepAngle = Math.PI / 4;
const idleDelay = 8000;
const dwell = 3500;

// Work in unwrapped angles so a step across ±π, or two quick presses, keeps its direction.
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

  function wait(delay) {
    if (automatic() && available()) timer = setTimeout(() => turn(1, false), delay);
  }

  function activity(keepManual = false) {
    if (keepManual && motion?.manual) return;
    cancel();
    wait(idleDelay);
  }

  function turn(direction, manual) {
    if (!available() || (!manual && !automatic())) return;
    const previous = manual && motion?.manual ? motion : null;
    const from = previous ? previous.angle : readAngle();
    const to = (previous ? previous.to : from) + direction * stepAngle;
    cancel();
    motion = { manual, angle: from, to };
    const start = performance.now();
    const duration = reducedMotion() ? 0 : manual ? 480 : 1600;

    function advance(now) {
      const t = duration ? Math.min(1, (now - start) / duration) : 1;
      const ease = t * t * (3 - 2 * t);
      motion.angle = from + (to - from) * ease;
      setAngle(motion.angle);
      if (t < 1) {
        frame = requestAnimationFrame(advance);
      } else {
        motion = null;
        frame = 0;
        wait(manual ? idleDelay : dwell);
      }
    }
    if (duration) frame = requestAnimationFrame(advance);
    else advance(start);
  }

  return { activity, step: direction => turn(direction, true) };
}
