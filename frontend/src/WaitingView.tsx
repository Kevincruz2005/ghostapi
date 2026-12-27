import * as api from "./api.ts";
import type { Desk } from "./api.ts";
import { RuleCard } from "./Outcome.tsx";
import { count, programName, STATUS, title, who } from "./words.ts";
import { Banner } from "./Banner.tsx";

interface Props {
  desk: Desk;
  onOpen: (page: number) => void;
  act: (work: () => Promise<unknown>) => Promise<void>;
  busy: boolean;
}

export function WaitingView({ desk, onOpen, act, busy }: Props) {
  const waiting = desk.pages.filter((p) => ["held", "proposed", "learning"].includes(p.status));
  const suggested = desk.rules.filter((r) => !r.active);
  const active = desk.rules.filter((r) => r.active);
  return (
    <div className="plain">
      <Banner colour="pink">
        <h1>{waiting.length ? `${count(waiting.length, "page")} waiting for a person` : "Nothing is waiting"}</h1>
        <p className="lead">
          GhostAPI files a page only if nothing about it is in doubt. Everything else ends up here, with the reason.
        </p>
      </Banner>
      <div className="window plain-body">
        <ul className="queue">
          {waiting.map((p) => (
            <li key={p.id}>
              <button onClick={() => onOpen(p.id)}>
                <strong>{title(p)}</strong>
                <span>{who(p) || programName(p.program)}</span>
                <span className={`mark mark-${p.status}`}>{STATUS[p.status]}</span>
                <span className="why">
                  {p.problems[0]?.message ?? "Every check fits. Confirm the first pages of this layout."}
                </span>
              </button>
            </li>
          ))}
        </ul>

        {suggested.map((rule) => (
          <RuleCard key={rule.id} rule={rule} act={act} busy={busy} />
        ))}

        <h2>Rules you approved</h2>
        {active.length ? (
          <ul className="rules">
            {active.map((rule) => (
              <li key={rule.id}>
                <span>
                  {rule.statement} <em>{rule.action === "skip" ? "Not filed." : "Filed."}</em>
                </span>
                <button disabled={busy} onClick={() => void act(() => api.dropRule(rule.id))}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p>None yet. When a page is held for a remark, you can decide once for all remarks that mean the same.</p>
        )}
      </div>
    </div>
  );
}
