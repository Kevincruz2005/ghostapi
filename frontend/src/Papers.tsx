/** Torn sheets of a multi-part form: canary, pink, mint and blue copies of the same printout. Decoration only. */

/** A torn edge that is the same on every visit. */
function torn(from: number, to: number, height: (x: number) => number): string {
  const points = [];
  for (let x = from, i = 0; x <= to; x += 9, i++) {
    const rough = Math.sin(i * 2.3) * 2.2 + Math.sin(i * 0.9 + 1) * 2.6 + ((i * 7) % 5) * 0.7;
    points.push(`${x} ${(height(x) + rough).toFixed(1)}`);
  }
  return `M${from} 400 L${points.join(" L")} L${to} 400 Z`;
}

const WORDS = [46, 78, 30, 62, 54, 88, 38, 70];
const slope = (start: number, rise: number) => (x: number) => start - rise * Math.sin((x / 460) * Math.PI * 0.55);

function Sheet({ bars, doubt }: { bars: string; doubt?: boolean }) {
  return (
    <g>
      <rect width="300" height="330" className="scrap-paper" />
      {[0, 2, 4, 6].map((row) => (
        <rect key={row} x="24" y={18 + row * 40} width="252" height="40" fill={bars} />
      ))}
      {Array.from({ length: 11 }, (_, i) => (
        <g key={i} className="scrap-hole">
          <circle cx="12" cy={18 + i * 30} r="4" />
          <circle cx="288" cy={18 + i * 30} r="4" />
        </g>
      ))}
      {WORDS.map((width, i) => (
        <g key={i} transform={`translate(38 ${32 + i * 34})`}>
          <rect width={width * 0.7} height="7" rx="2" className="scrap-form" />
          <rect x={width * 0.7 + 12} width={width} height="7" rx="2" className="scrap-value" />
        </g>
      ))}
      {doubt && <path d="M34 82 q9 -7 18 0 t18 0 t18 0 t18 0 t18 0 t18 0" className="scrap-pencil" />}
    </g>
  );
}

export function Papers() {
  return (
    <div className="scraps" aria-hidden="true">
      <svg className="scrap scrap-left" viewBox="0 0 460 400">
        <path className="copy copy-pink" d={torn(-10, 460, (x) => 150 + x * 0.42)} />
        <path className="copy-inner" d={torn(-10, 460, (x) => 164 + x * 0.42)} />
        <g className="copy" transform="translate(-40 138) rotate(-9)">
          <Sheet bars="var(--mint)" />
        </g>
        <path className="copy copy-blue" d={torn(-10, 460, slope(400, 88))} />
      </svg>
      <svg className="scrap scrap-right" viewBox="0 0 460 400">
        <path className="copy copy-blue" d={torn(0, 470, (x) => 330 - x * 0.46)} />
        <g className="copy" transform="translate(196 128) rotate(8)">
          <Sheet bars="var(--lilac)" doubt />
        </g>
        <path className="copy copy-mint" d={torn(0, 470, (x) => 404 - x * 0.2)} />
      </svg>
    </div>
  );
}
