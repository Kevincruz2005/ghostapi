import type { CSSProperties } from "react";
import type { PageDetail, Word } from "./api.ts";
import { plainName } from "./words.ts";

const MARGIN = 26; // the strip with the feed holes
const BAR = 36; // three printed lines
const TOP = 24; // blank paper above the first line

interface Props {
  page: PageDetail;
  lit: ReadonlySet<number>;
  onLight: (words: number[]) => void;
}

/** The printed page. Every word takes the colour of what explains it. */
export function Sheet({ page, lit, onLight }: Props) {
  const tractor = !page.program.startsWith("gnucash");
  const side = tractor ? MARGIN : 0;
  const lift = TOP - (Math.min(...page.words.map((w) => w.y)) - 12);
  const bottom = Math.max(...page.words.map((w) => w.y)) + lift + 24;
  const width = page.width + side * 2;
  const doubted = new Set(page.problems.flatMap((p) => p.words));
  const fixed = new Set(page.fixed);
  const cellOf = new Map(page.cells.flatMap((cell) => cell.words.map((id) => [id, cell] as const)));

  const kind = (word: Word) =>
    doubted.has(word.id) ? "doubt" : cellOf.has(word.id) ? "value" : fixed.has(word.id) ? "form" : "loose";

  return (
    <svg
      className={`sheet ${tractor ? "sheet-tractor" : "sheet-plain"}`}
      viewBox={`0 0 ${width} ${bottom}`}
      role="img"
      aria-label={`Printed page ${page.id}: ${page.words.map((w) => w.text).join(" ")}`}
      onMouseLeave={() => onLight([])}
    >
      <defs>
        <pattern id="bars" width={width} height={BAR * 2} patternUnits="userSpaceOnUse">
          <rect className="bar" width={width} height={BAR} />
        </pattern>
        <pattern id="holes" width={MARGIN} height={BAR} patternUnits="userSpaceOnUse">
          <circle className="hole" cx={MARGIN / 2} cy={BAR / 2} r="4.6" />
        </pattern>
      </defs>
      <rect className="paper" width={width} height={bottom} />
      {tractor && (
        <>
          <rect x={side} width={page.width} height={bottom} fill="url(#bars)" />
          <rect width={side} height={bottom} fill="url(#holes)" />
          <rect x={width - side} width={side} height={bottom} fill="url(#holes)" />
          <path className="perforation" d={`M${side} 0V${bottom}M${width - side} 0V${bottom}`} />
        </>
      )}
      {page.words.map((word) => {
        const cell = cellOf.get(word.id);
        const delay = { "--turn": `${Math.round(((word.y + lift) / bottom) * 700)}ms` } as CSSProperties;
        const x = word.x0 + side;
        const y = word.y + lift;
        const length = word.x1 - word.x0;
        return (
          <g
            key={word.id}
            className={`word word-${kind(word)} ${lit.has(word.id) ? "word-lit" : ""}`}
            style={delay}
            onMouseEnter={() => onLight(cell ? cell.words : [word.id])}
          >
            <rect className="glow" x={x - 2} y={y - 10} width={length + 4} height={13} rx="2" />
            <text
              x={x}
              y={y - (tractor ? 2 : 3)}
              fontSize={tractor ? 12 : word.size * 0.92}
              textLength={length}
              lengthAdjust="spacingAndGlyphs"
            >
              {word.text}
            </text>
            {doubted.has(word.id) && (
              <path
                className="pencil"
                d={`M${x - 3} ${y + 1.5}q${length / 4} 2.6 ${length / 2 + 2} .6t${length / 2 + 4} -.4`}
              />
            )}
            <title>{cell ? plainName(cell.name) : fixed.has(word.id) ? "Part of the form" : "Not explained"}</title>
          </g>
        );
      })}
    </svg>
  );
}

export function Legend() {
  return (
    <ul className="legend">
      <li className="legend-value">Value</li>
      <li className="legend-form">Part of the form</li>
      <li className="legend-doubt">In doubt</li>
    </ul>
  );
}
