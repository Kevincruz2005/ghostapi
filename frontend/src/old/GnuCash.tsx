import { useEffect, useState } from "react";
import { printSample, samples, type Sample } from "../api.ts";

interface Props {
  printed: ReadonlySet<string>;
  onPrint: (work: () => Promise<{ page: number }>) => Promise<void>;
  busy: boolean;
}

/** Real invoices, laid out and printed by GnuCash itself. */
export function GnuCash({ printed, onPrint, busy }: Props) {
  const [list, setList] = useState<Sample[]>([]);
  useEffect(() => {
    let current = true;
    samples()
      .then((found) => current && setList(found))
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, []);

  return (
    <div className="gnucash">
      <p>
        These invoices were laid out and printed by GnuCash 5.17, which this project did not write. The clinic in them
        is made up.
      </p>
      <ul>
        {list.map((s) => (
          <li key={s.name}>
            <button disabled={busy} onClick={() => void onPrint(() => printSample(s.name))}>
              <strong>{s.number}</strong>
              <span>{s.customer}</span>
              <span className="amount">{s.total}</span>
              {s.note && <em>{s.note}</em>}
              {s.change && <em className="tampered">Changed after printing: {s.change}</em>}
              {printed.has(s.number) && <small>Printed</small>}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
