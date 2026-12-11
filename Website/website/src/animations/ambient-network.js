export function mountAmbientNetwork(canvas) {
  if (!canvas) return () => {};
  const context = canvas.getContext('2d', { alpha: true });
  if (!context) return () => {};
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const nodes = Array.from({ length: 18 }, (_, i) => ({
    x: .08 + ((i * 37) % 83) / 100,
    y: .08 + ((i * 61) % 82) / 100,
    phase: i * .77,
    color: i % 3 === 0 ? '#8df8df' : i % 3 === 1 ? '#57cfff' : '#6eddbb'
  }));
  const links = [];
  nodes.forEach((node, i) => {
    const near = nodes.map((other, j) => ({ j, d: Math.hypot(node.x - other.x, node.y - other.y) }))
      .filter(x => x.j !== i && x.d < .34).sort((a, b) => a.d - b.d).slice(0, 2);
    near.forEach(x => { if (x.j > i) links.push([i, x.j]); });
  });
  const dust = Array.from({ length: 34 }, (_, i) => ({
    x: (i * .61803398875) % 1,
    y: (i * .41421356237) % 1,
    speed: .000008 + (i % 5) * .000003,
    phase: i * 1.37,
    radius: .7 + (i % 3) * .4
  }));
  let width = 0, height = 0, dpr = 1, frameId = 0, active = !document.hidden, disposed = false;
  const resize = () => {
    const rect = canvas.getBoundingClientRect();
    width = rect.width; height = rect.height;
    if (!width || !height) return;
    dpr = Math.min(devicePixelRatio || 1, 1.5);
    canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
    context.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw(performance.now());
    schedule();
  };
  const draw = time => {
    if (!width || !height) return;
    context.clearRect(0, 0, width, height);
    const point = n => [n.x * width, n.y * height];
    links.forEach(([a, b], i) => {
      const p = point(nodes[a]), q = point(nodes[b]);
      context.beginPath(); context.moveTo(...p); context.lineTo(...q);
      context.strokeStyle = i % 3 ? 'rgba(61,192,202,.10)' : 'rgba(76,241,192,.14)';
      context.lineWidth = 1; context.stroke();
      if (!reduced) {
        const t = (time / 3600 + i * .173) % 1, x = p[0] + (q[0] - p[0]) * t, y = p[1] + (q[1] - p[1]) * t;
        const glow = context.createRadialGradient(x, y, 0, x, y, 7);
        glow.addColorStop(0, 'rgba(143,255,221,.46)'); glow.addColorStop(1, 'rgba(71,229,203,0)');
        context.fillStyle = glow; context.beginPath(); context.arc(x, y, 7, 0, Math.PI * 2); context.fill();
      }
    });
    nodes.forEach(n => {
      const [x, y] = point(n), pulse = reduced ? .5 : .5 + .5 * Math.sin(time / 1700 + n.phase);
      context.beginPath(); context.arc(x, y, 2 + pulse * 2.2, 0, Math.PI * 2);
      context.fillStyle = n.color; context.globalAlpha = .2 + pulse * .24; context.fill();
      context.beginPath(); context.arc(x, y, 4 + pulse * 4, 0, Math.PI * 2);
      context.strokeStyle = n.color; context.globalAlpha = .12 + pulse * .14; context.lineWidth = 1; context.stroke();
    });
    dust.forEach(p => {
      if (!reduced) { p.x = (p.x + p.speed) % 1; p.y += Math.sin(time / 2600 + p.phase) * .000025; if (p.y < .03) p.y = .97; if (p.y > .97) p.y = .03; }
      const shimmer = reduced ? .4 : .22 + .22 * (1 + Math.sin(time / 1100 + p.phase));
      context.beginPath(); context.arc(p.x * width, p.y * height, p.radius, 0, Math.PI * 2);
      context.fillStyle = `rgba(177,255,238,${shimmer})`; context.fill();
    });
    context.globalAlpha = 1;
  };
  const schedule = () => {
    if (!reduced && active && !disposed && !frameId) frameId = requestAnimationFrame(tick);
  };
  const tick = time => { frameId = 0; if (!active || disposed) return; draw(time); schedule(); };
  const onVisibility = () => { active = !document.hidden; if (active) { draw(performance.now()); schedule(); } else { cancelAnimationFrame(frameId); frameId = 0; } };
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  document.addEventListener('visibilitychange', onVisibility);
  resize();
  return () => {
    disposed = true; cancelAnimationFrame(frameId); observer.disconnect();
    document.removeEventListener('visibilitychange', onVisibility);
  };
}
