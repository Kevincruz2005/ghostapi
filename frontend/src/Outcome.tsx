import { useState } from "react";
import * as api from "./api.ts";
import type { Action, Desk, PageDetail, Rule } from "./api.ts";
import { longDate, plainName, STATUS } from "./words.ts";

interface Props {
  page: PageDetail;
  desk: Desk;
  act: (work: () => Promise<unknown>) => Promise<void>;
  busy: boolean;
}

const NUMERIC = new Set(["number", "money", "percent"]);
const STRANGE = ["missing wording", "missing value", "moved", "unexplained", "incomplete row", "wrong form"];

export function Outcome({ page, desk, act, busy }: Props) {
  const needed = 3;
  const unread = page.status === "learning" || page.problems.some((p) => STRANGE.includes(p.kind));
  const alike = desk.pages.filter(
    (p) => p.program === page.program && (p.status === "learning" || p.problems.some((x) => STRANGE.includes(x.kind))),
  ).length;
  // The pages that a layout was learned from are read again one after the other.
  const justLearned = desk.layouts.some((l) => l.program === page.program && l.created >= page.received);

  return (
    <section className="outcome" aria-label="What happened to this page" aria-live="polite">
      <p className={`stamp stamp-${page.status}`}>{STATUS[page.status]}</p>
      <Reason page={page} />
      {page.dates.map((date) => (
        <fieldset className="question" key={date.printed}>
          <legend>Which day is {date.printed}? Your answer settles it for every page of this program.</legend>
          {date.meanings.map((day) => (
            <button
              key={day}
              disabled={busy}
              onClick={() => void act(() => api.settleDate(page.id, date.printed, day))}
            >
              {longDate(day)}
            </button>
          ))}
        </fieldset>
      ))}
      {unread && alike < needed && !justLearned && !desk.agents_off && (
        <p className="hint">
          Agents can learn a layout from {needed} pages. So far there {alike === 1 ? "is 1" : `are ${alike}`}, so print{" "}
          {needed - alike} more.
        </p>
      )}
      {page.status === "learning" && alike >= needed && (
        <p className="hint">
          {desk.agents_off
            ? `The agents cannot learn this layout now. ${desk.agents_off}.`
            : desk.learning.includes(page.program)
              ? "Two agents are describing this layout, and a third checks it by eye. It takes about half a minute."
              : "The agents could not agree on how to read these pages, so nothing was filed. One more page of the same kind lets them try again."}
        </p>
      )}
      {(page.status === "held" || page.status === "proposed") && !page.dates.length && (
        <Decide page={page} rules={desk.rules} agentsOff={desk.agents_off} act={act} busy={busy} unread={unread} />
      )}
    </section>
  );
}

function Reason({ page }: { page: PageDetail }) {
  if (page.problems.length) {
    const shown = page.problems.slice(0, 4);
    return (
      <ul className="reasons">
        {shown.map((problem) => (
          <li key={problem.message}>{problem.message}</li>
        ))}
        {page.problems.length > shown.length && <li>and {page.problems.length - shown.length} more like these</li>}
      </ul>
    );
  }
  const text: Partial<Record<PageDetail["status"], string>> = {
    new: "The page is being read.",
    learning: "No layout explains this page yet, so nothing was filed.",
    proposed: "Every word is explained and every check fits. This layout is new, so a person confirms its first pages.",
    filed: "Every word is explained, every check fits, and the record was filed once.",
    repeat: "The same record was filed before. Nothing was done a second time.",
    skipped: page.decided_by.startsWith("rule")
      ? "A rule you approved covers the remark on this page."
      : "A person decided not to file this page.",
  };
  return <p className="reason">{text[page.status]}</p>;
}

function Decide({
  page,
  rules,
  agentsOff,
  act,
  busy,
  unread,
}: Pick<Props, "page" | "act" | "busy"> & { rules: Rule[]; agentsOff: string; unread: boolean }) {
  const remark = page.problems.some((p) => p.kind.startsWith("remark"));
  const waiting = rules.find((r) => r.page === page.id && !r.active);
  const decide = (action: Action) => void act(() => api.decide(page.id, action));

  if (waiting) return <RuleCard rule={waiting} act={act} busy={busy} />;
  return (
    <div className="decide">
      <div className="buttons">
        {!unread && (
          <button className="primary" disabled={busy} onClick={() => decide("file")}>
            File it
          </button>
        )}
        <button disabled={busy} onClick={() => decide("skip")}>
          Do not file it
        </button>
      </div>
      {remark && (
        <div className="always">
          <p>Decide once for every remark that means the same:</p>
          <button disabled={busy || !!agentsOff} onClick={() => void act(() => api.suggestRule(page.id, "skip"))}>
            Never file these
          </button>
          <button disabled={busy || !!agentsOff} onClick={() => void act(() => api.suggestRule(page.id, "file"))}>
            Always file these
          </button>
          {agentsOff && <p className="aside">An agent would write the rule. {agentsOff}.</p>}
        </div>
      )}
    </div>
  );
}

export function RuleCard({ rule, act, busy }: { rule: Rule } & Pick<Props, "act" | "busy">) {
  const against = rule.trial.filter((t) => t.against_person);
  const others = rule.trial.filter((t) => !t.origin);
  return (
    <article className="rule">
      <h2 className="label">Suggested rule</h2>
      <blockquote>{rule.statement}</blockquote>
      <p>
        {rule.action === "skip" ? "Pages it covers are not filed. " : "Pages it covers are filed. "}
        {others.length
          ? `Tried on every earlier page, it would also have decided ${others.length === 1 ? "this one" : "these"}:`
          : "Tried on every earlier page, it covers no other one."}
      </p>
      {others.length > 0 && (
        <ul>
          {others.map((t) => (
            <li key={t.page} className={t.against_person ? "against" : ""}>
              Page {t.page}, “{t.remark}”: {STATUS[t.before]} becomes {STATUS[t.after]}
            </li>
          ))}
        </ul>
      )}
      {against.length > 0 && (
        <p className="against">This would undo a decision a person made, so it cannot be approved.</p>
      )}
      <div className="buttons">
        <button
          className="primary"
          disabled={busy || against.length > 0}
          onClick={() => void act(() => api.approveRule(rule.id))}
        >
          Approve rule
        </button>
        <button disabled={busy} onClick={() => void act(() => api.dropRule(rule.id))}>
          Discard
        </button>
      </div>
    </article>
  );
}

interface RecordProps {
  page: PageDetail;
  lit: ReadonlySet<number>;
  onLight: (words: number[]) => void;
}

/** The typed data. Pointing at a value lights up the words it was read from. */
export function Record({ page, lit, onLight }: RecordProps) {
  const [raw, setRaw] = useState(false);
  const single = page.cells.filter((c) => c.row === null);
  const rows = Map.groupBy(
    page.cells.filter((c) => c.row !== null),
    (c) => c.row,
  );
  const names = [...new Set(page.cells.filter((c) => c.row !== null).map((c) => c.name))];
  if (!page.cells.length) return null;
  return (
    <div className="record">
      <div className="record-head">
        <h2 className="label">The record</h2>
        <button className="quiet" onClick={() => setRaw(!raw)} aria-pressed={raw}>
          {raw ? "Show as a list" : "Show as JSON"}
        </button>
      </div>
      {raw ? (
        <pre>{JSON.stringify(page.record, null, 2)}</pre>
      ) : (
        <>
          <dl>
            {single.map((cell) => (
              <div
                key={cell.name}
                className={cell.words.some((w) => lit.has(w)) ? "lit" : ""}
                onMouseEnter={() => onLight(cell.words)}
                onMouseLeave={() => onLight([])}
              >
                <dt>{plainName(cell.name)}</dt>
                <dd>{cell.value ?? cell.printed}</dd>
              </div>
            ))}
          </dl>
          {rows.size > 0 && (
            <div className="lines-scroll">
              <table className="lines">
                <thead>
                  <tr>
                    {names.map((name) => (
                      <th key={name} scope="col">
                        {plainName(name)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[...rows.entries()].map(([row, cells]) => (
                    <tr
                      key={row}
                      className={cells.some((c) => c.words.some((w) => lit.has(w))) ? "lit" : ""}
                      onMouseEnter={() => onLight(cells.flatMap((c) => c.words))}
                      onMouseLeave={() => onLight([])}
                    >
                      {names.map((name) => {
                        const cell = cells.find((c) => c.name === name);
                        return (
                          <td key={name} className={cell && NUMERIC.has(cell.kind) ? "amount" : ""}>
                            {cell?.value ?? cell?.printed}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
