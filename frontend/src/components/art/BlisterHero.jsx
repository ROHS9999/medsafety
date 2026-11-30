// Original SVG art inspired by the theme: a blister pack, pills pop open one by one, a small red figure climbs out.
export default function BlisterHero({ className = '' }) {
  const pills = [[60, 70], [170, 40], [90, 170], [200, 150], [120, 270]]
  return (
    <svg viewBox="0 0 300 340" className={className} role="img" aria-label="Illustration: a blister pack with a small person stepping out of a pill">
      <g transform="rotate(-22 150 170)">
        <rect x="20" y="30" width="260" height="290" rx="18" className="fill-charcoal" />
        <rect x="12" y="22" width="260" height="290" rx="18" className="fill-surface2" />
        <rect x="12" y="22" width="260" height="290" rx="18" fill="url(#d)" />
        {pills.map(([x, y], i) => (
          <g key={i} className="pop" style={{ animationDelay: `${0.2 + i * 0.25}s`, transformOrigin: `${x + 30}px ${y + 55}px` }}>
            <rect x={x} y={y} width="60" height="110" rx="30" className="fill-bg stroke-primary" strokeWidth="3" />
            {i !== 1 && <rect x={x + 18} y={y + 22} width="24" height="66" rx="12" className="fill-accent" />}
          </g>))}
      </g>
      <g className="step-out"><circle cx="248" cy="92" r="11" className="fill-accent" /><path d="M236 106h24l8 30-12 4-6 40h-8l-2-34-8 34h-8l4-44z" className="fill-accent" /></g>
      <defs><pattern id="d" width="9" height="9" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.2" className="fill-primary" opacity=".3" /></pattern></defs>
    </svg>)
}
