import { useEffect, useRef } from "react";

/**
 * Ambient starfield canvas that reacts to the pointer.
 * Ported verbatim from the design (app/page.tsx), minus TS annotations, and
 * expanded from the original one-liner so it's maintainable.
 */
export default function ParticleField() {
  const ref = useRef(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;

    // Respect the reduced-motion preference — the CSS already hides the
    // canvas, so don't burn a rAF loop for something nobody can see.
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (reduceMotion.matches) return;

    const particles = Array.from({ length: 60 }, () => ({
      x: Math.random(),
      y: Math.random(),
      r: Math.random() * 1.5 + 0.3,
      s: Math.random() * 0.0003 + 0.0001,
      drift: Math.random() * 16,
    }));

    const pointer = { x: -1000, y: -1000 };
    let frame = 0;

    const resize = () => {
      canvas.width = innerWidth * devicePixelRatio;
      canvas.height = innerHeight * devicePixelRatio;
      ctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
    };

    const move = (event) => {
      pointer.x = event.clientX;
      pointer.y = event.clientY;
    };

    const draw = (t) => {
      ctx.clearRect(0, 0, innerWidth, innerHeight);
      particles.forEach((p) => {
        let x = p.x * innerWidth + Math.sin(t * p.s + p.drift) * 12;
        let y = (p.y * innerHeight + t * p.s * 140) % innerHeight;
        const dx = x - pointer.x;
        const dy = y - pointer.y;
        const distance = Math.hypot(dx, dy);
        if (distance < 150) {
          const force = (150 - distance) / 150;
          x += (dx / (distance || 1)) * force * 26;
          y += (dy / (distance || 1)) * force * 26;
        }
        const glow = 210 + Math.round(Math.max(0, 30 - distance / 5));
        ctx.fillStyle = `rgba(190, ${glow}, 214, .4)`;
        ctx.beginPath();
        ctx.arc(x, y, p.r, 0, Math.PI * 2);
        ctx.fill();
      });
      frame = requestAnimationFrame(draw);
    };

    resize();
    addEventListener("resize", resize);
    addEventListener("mousemove", move, { passive: true });
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      removeEventListener("resize", resize);
      removeEventListener("mousemove", move);
    };
  }, []);

  return <canvas ref={ref} className="particle-field" aria-hidden="true" />;
}
