import * as api from "./api.ts";
import type { Bridge, Desk, PageDetail, Take, Way } from "./api.ts";
import { plainName, programName } from "./words.ts";

const IN_LINE = "lines.";
const bare = (name: string) => plainName(name.replace(IN_LINE, ""));
const small = (name: string) => bare(name).toLowerCase() + (name.startsWith(IN_LINE) ? " of each line" : "");

function carried(take: Take): string {
  if (take.printed === null) return `${plainName(take.to)} is always ${take.always}`;
  if (take.table) return `${bare(take.printed)} becomes the ${small(take.to)}, from the list of ${take.table}`;
  const same = take.printed.replace(IN_LINE, "") === take.to;
  return same ? `${bare(take.printed)} stays as it is` : `${bare(take.printed)} becomes the ${small(take.to)}`;
}

/** Every value of the first paper next to the same one on the second. Code compared them before this was shown. */
export function BothPapers({
  first,
  second,
  bridge,
  way,
  onLight,
}: {
  first: PageDetail;
  second: PageDetail;
  bridge: Bridge;
  way: Way;
  onLight: (words: number[]) => void;
}) {
  const plan = bridge.plan;
  if (!plan) return null;
  const cell = (page: PageDetail, name: string | undefined, at: number | null) =>
    page.cells.find((c) => c.name === name?.replace(IN_LINE, "") && c.row === at);
  const row = (name: string, other: string | undefined, at: number | null) => {
    const there = cell(second, other, at);
    return (
      <tr key={`${name} ${at}`} onMouseEnter={() => onLight(there?.words ?? [])} onMouseLeave={() => onLight([])}>
        <th scope="row">
          {bare(name)} {at === null ? "" : at + 1}
        </th>
        <td>{cell(first, name, at)?.printed || "blank"}</td>
        <td>{there?.printed || "blank"}</td>
      </tr>
    );
  };
  const taken = (takes: Take[], links: Record<string, string[]>, at: number | null) =>
    takes.map((t) => t.printed && !(t.table && at !== null) && row(t.printed, links[t.to]?.[0], at));
  const sums = Object.entries(plan.sums);
  const lines = new Set(first.cells.map((c) => c.row).filter((at) => at !== null));
  return (
    <div className="record">
      <h2 className="label">Both papers</h2>
      <table className="lines">
        <thead>
          <tr>
            <th>Value</th>
            <th>{programName(bridge.source)}</th>
            <th>{programName(bridge.target)}</th>
          </tr>
        </thead>
        <tbody>
          {sums.map(([name, others]) => !name.startsWith(IN_LINE) && row(name, others[0], null))}
          {taken(plan.page, way.links?.page ?? {}, null)}
          {[...lines].map((at) => [
            taken(plan.lines, way.links?.line ?? {}, at),
            sums.map(([name, others]) => name.startsWith(IN_LINE) && row(name, others[0], at)),
          ])}
        </tbody>
      </table>
    </div>
  );
}

/** What goes from one program into the other, for the person who approves it. */
export function Connected({
  desk,
  busy,
  act,
}: {
  desk: Desk;
  busy: boolean;
  act: (w: () => Promise<unknown>) => void;
}) {
  const bridge = desk.bridge;
  if (!bridge) return null;
  const [from, into] = [programName(bridge.source), programName(bridge.target)];
  const said = desk.events.find((e) => e.who === "bridge")?.what;
  const plan = bridge.plan;
  return (
    <section className="band">
      <h2>
        What goes from {from} into {into}
      </h2>
      <p>
        An agent said which value goes where. Code entered a few pages on a practice copy, and found by itself which
        amounts are the same on both papers. No amount can be left out without anyone knowing.
      </p>
      {plan && (
        <div className="learned-parts">
          <div>
            <h3>Carried</h3>
            <ul className="laws">
              {[...plan.page, ...plan.lines].map((take) => (
                <li key={take.to}>{carried(take)}</li>
              ))}
            </ul>
          </div>
          <div>
            <h3>Compared and checked</h3>
            <ul className="laws">
              {Object.entries(plan.sums).map(([name, others]) => (
                <li key={name}>
                  {plainName(small(name))} has to agree with {others.map(small).join(" and ")} in {into}
                </li>
              ))}
              {Object.entries(plan.required).map(([name, value]) => (
                <li key={name}>
                  {bare(name)} has to be <kbd>{value}</kbd>, or a person looks at it
                </li>
              ))}
              <li>Not carried: {plan.left_out.map(small).join(", ")}</li>
            </ul>
          </div>
        </div>
      )}
      {!bridge.approved && (
        <div className="buttons">
          {plan && (
            <button className="primary" disabled={busy || bridge.learning} onClick={() => act(api.approveBridge)}>
              Approve it
            </button>
          )}
          <button disabled={busy || bridge.learning || !!desk.agents_off} onClick={() => act(api.learnBridge)}>
            {bridge.learning ? "An agent is at work" : "Let an agent find out what goes where"}
          </button>
          {said && <p className="aside">{said}</p>}
        </div>
      )}
    </section>
  );
}
