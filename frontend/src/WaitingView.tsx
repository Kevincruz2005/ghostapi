import * as api from "./api.ts";
import type { Desk } from "./api.ts";
import { RuleCard } from "./Outcome.tsx";
import { programName, STATUS, title, waitingFor, who } from "./words.ts";
import { Banner } from "./Banner.tsx";

interface Props {
  desk: Desk;
  onOpen: (page: number) => void;
  act: (work: () => Promise<unknown>) => Promise<void>;
  busy: boolean;
}

export function WaitingView({ desk, onOpen, act, busy }: Props) {
  const { pages, notCarried, entries, count: waiting } = waitingFor(desk);
  const suggested = desk.rules.filter((r) => !r.active);
  const active = desk.rules.filter((r) => r.active);
  return (
    <div className="plain">
      <Banner colour="pink">
        <h1>{waiting ? `${waiting} waiting for a person` : "Nothing is waiting"}</h1>
        <p className="lead">
          GhostAPI files or enters something only if nothing about it is in doubt. Everything else ends up here, with
          the reason.
        </p>
      </Banner>
      <div className="window plain-body">
        <ul className="queue">
          {pages.map((p) => (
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
          {notCarried.map((c) => {
            const filed = desk.filed.find((f) => f.id === c.entry);
            return (
              <li key={`carried ${c.entry}`}>
                <button disabled={busy} onClick={() => void act(() => api.carryAgain(c.entry))}>
                  <strong>{filed?.key}</strong>
                  <span>Not entered into {programName(desk.bridge?.target ?? "")}</span>
                  <span className="mark mark-held">Try again</span>
                  <span className="why">{c.problem}</span>
                </button>
              </li>
            );
          })}
          {entries.map((r) => (
            <li key={`request ${r.id}`}>
              <button disabled={busy} onClick={() => void act(() => api.lookAgain(r.id))}>
                <strong>{r.number.replace(/^0+/, "") || `Request ${r.id}`}</strong>
                <span>Entered into {programName(desk.way?.program ?? "")}, but not proven</span>
                <span className="mark mark-held">Look again</span>
                <span className="why">{r.message}</span>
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
