import { useLayoutEffect, useRef, useState } from "react";
import type { View } from "./place.ts";

const PLACES: [View, string][] = [
  ["desk", "Desk"],
  ["enter", "Enter"],
  ["waiting", "Waiting"],
  ["layouts", "What it learned"],
  ["api", "API"],
  ["docs", "Docs"],
];

/** The way to every view. One pill lies under the open one and glides to the next. */
export function Nav({ view, waiting }: { view: View; waiting: number }) {
  const nav = useRef<HTMLElement>(null);
  const [pill, setPill] = useState<{ translate: string; width: number; height: number } | null>(null);

  useLayoutEffect(() => {
    const measure = () => {
      const open = nav.current?.querySelector<HTMLElement>("[aria-current]");
      setPill(
        open
          ? {
              translate: `${open.offsetLeft}px ${open.offsetTop}px`,
              width: open.offsetWidth,
              height: open.offsetHeight,
            }
          : null,
      );
    };
    measure();
    // Fonts that arrive late, the number of waiting pages and a narrow window all move the links.
    const sizes = new ResizeObserver(measure);
    for (const element of [nav.current, ...(nav.current?.querySelectorAll("a") ?? [])])
      if (element) sizes.observe(element);
    return () => sizes.disconnect();
  }, [view]);

  return (
    <nav aria-label="Main" ref={nav}>
      {pill && <span className="pill" style={pill} />}
      {PLACES.map(([place, name]) => (
        <a key={place} href={`#/${place}`} aria-current={view === place ? "page" : undefined}>
          {name}
          {place === "waiting" && waiting > 0 && <span className="badge">{waiting}</span>}
        </a>
      ))}
    </nav>
  );
}
