import { useEffect, useState } from "react";
import * as api from "./api.ts";
import type { Desk, LayoutDetail } from "./api.ts";
import { count, plainName, programName } from "./words.ts";
import { Banner } from "./Banner.tsx";

interface Props {
  desk: Desk;
  act: (work: () => Promise<unknown>) => Promise<void>;
  busy: boolean;
  onEmpty: () => void;
  onFurnished: () => void;
}

export function LayoutsView({ desk, act, busy, onEmpty, onFurnished }: Props) {
  const failed = desk.tests.filter((t) => !t.passed).length;
  return (
    <div className="plain">
      <Banner colour="mint">
        <h1>What it learned</h1>
        <p className="lead">
          Agents describe a layout once. After that, code reads every page without asking a model, and checks it against
          rules it found by itself in the first pages.
        </p>
      </Banner>
      <div className="window plain-body">
        {desk.layouts.map((layout) => (
          <Learned key={layout.id} id={layout.id} desk={desk} />
        ))}
        {!desk.layouts.length && <p>No layout yet. Print three pages of one program to have one learned.</p>}

        <section>
          <h2>Saved tests</h2>
          <p>
            Every page a person confirmed or rejected is kept. They all have to come out the same before a rule is
            allowed.{" "}
            {desk.tests.length > 0 &&
              (failed
                ? `${count(failed, "test")} of ${desk.tests.length} failed last time.`
                : `All ${desk.tests.length} passed last time.`)}
          </p>
          <button disabled={busy || !desk.tests.length} onClick={() => void act(() => api.runTests())}>
            Run {count(desk.tests.length, "test")} now
          </button>
        </section>

        <section>
          <h2>Watch it learn from nothing</h2>
          <p>
            An empty desk knows no program. Print three bills on it and the agents start. It takes about half a minute.
          </p>
          <div className="buttons">
            <button disabled={busy || !!desk.agents_off} onClick={onEmpty}>
              Start with an empty desk
            </button>
            <button disabled={busy} onClick={onFurnished}>
              Get a new furnished desk
            </button>
          </div>
          {desk.agents_off && <p className="aside">The agents cannot learn now. {desk.agents_off}.</p>}
        </section>
      </div>
    </div>
  );
}

function Learned({ id, desk }: { id: number; desk: Desk }) {
  const [detail, setDetail] = useState<LayoutDetail | null>(null);
  const summary = desk.layouts.find((l) => l.id === id);
  const checks = summary?.checks;
  useEffect(() => {
    let current = true;
    api
      .layout(id)
      .then((found) => current && setDetail(found))
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [id, checks]);
  if (!summary) return null;
  // The demo brings some layouts without the pages they were learned from.
  const elsewhere = summary.program === desk.way?.program ? "a practice copy" : "pages it printed earlier";
  const read = desk.pages.filter((p) => p.layout === id).length;
  return (
    <article className={`learned ${summary.retired ? "learned-old" : ""}`}>
      <h2>
        {programName(summary.program)} {summary.document}
      </h2>
      <p>
        Learned from {summary.sources.length ? count(summary.sources.length, "page") : elsewhere} and used for{" "}
        {count(read, "page")}.{" "}
        {summary.retired
          ? "A newer layout took over after the program changed."
          : summary.trusted
            ? "Trusted: it files on its own."
            : `Not trusted yet: ${summary.approved} of ${desk.confirmations_needed} pages confirmed.`}
      </p>
      {detail && (
        <div className="learned-parts">
          <div>
            <h3>Checks it found by itself</h3>
            <ul className="laws">
              {detail.laws.map((law) => (
                <li key={law.says}>{law.says.replaceAll("_", " ")}</li>
              ))}
            </ul>
          </div>
          <div hidden={!detail.protection.length}>
            <h3>What it would notice</h3>
            <p>
              One digit of each value was changed again and again. The bar shows how often the page was held. A short
              bar is a value that nothing on the paper can confirm.
            </p>
            <table className="protection">
              <tbody>
                {detail.protection.map((p) => (
                  <tr key={p.name}>
                    <th scope="row">{plainName(p.name.replace("lines.", ""))}</th>
                    <td>
                      <meter min={0} max={p.tried} value={p.caught}>
                        {p.caught} of {p.tried}
                      </meter>
                    </td>
                    <td className="share">
                      {p.caught} of {p.tried}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </article>
  );
}
