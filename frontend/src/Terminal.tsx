import type { Shown } from "./useReplay.ts";

/** The green screen of the old program, with its cursor. */
export function Terminal({ screen, program }: { screen: Shown | null; program: string }) {
  return (
    <div className="terminal" role="img" aria-label={`Terminal of ${program}`}>
      {screen ? (
        <pre>
          {screen.lines.map((line, row) => {
            const text = line.padEnd(80);
            return row === screen.row ? (
              <span key={row}>
                {text.slice(0, screen.column)}
                <i>{text[screen.column] ?? " "}</i>
                {text.slice(screen.column + 1)}
                {"\n"}
              </span>
            ) : (
              `${text}\n`
            );
          })}
        </pre>
      ) : (
        <p>Nobody is at the terminal. Enter an invoice to see it being typed.</p>
      )}
    </div>
  );
}
