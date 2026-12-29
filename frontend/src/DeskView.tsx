import { useEffect, useMemo, useState } from "react";
import * as api from "./api.ts";
import type { Desk, PageDetail } from "./api.ts";
import { Banner } from "./Banner.tsx";
import { csvOf, download } from "./csv.ts";
import { GnuCash } from "./old/GnuCash.tsx";
import type { Version } from "./old/medibill.ts";
import { OldProgram } from "./old/OldProgram.tsx";
import { Outcome, Record } from "./Outcome.tsx";
import { OwnFile } from "./OwnFile.tsx";
import { Legend, Sheet } from "./Sheet.tsx";
import { count, STATUS, title, who } from "./words.ts";

export type Program = "medibill" | "gnucash" | "own";

interface Props {
  desk: Desk;
  open: number | null;
  onOpen: (page: number | null) => void;
  program: Program;
  onProgram: (program: Program) => void;
  version: Version;
  onUpdate: (version: Version) => void;
  act: (work: () => Promise<unknown>) => Promise<void>;
  watch: () => Promise<void>;
  busy: boolean;
}

const FIRST_BILL = 48200;
const LOOKING = 700;

export function DeskView({ desk, open, onOpen, program, onProgram, version, onUpdate, act, watch, busy }: Props) {
  const [sent, setSent] = useState(0);
  const [page, setPage] = useState<PageDetail | null>(null);
  const [lit, setLit] = useState<ReadonlySet<number>>(new Set());

  const summary = desk.pages.find((p) => p.id === open);
  const state = summary ? `${summary.status} ${summary.layout} ${summary.problems.length} ${desk.rules.length}` : "";

  useEffect(() => {
    if (open === null) return;
    let timer: number | undefined;
    let current = true;
    const look = async () => {
      try {
        const found = await api.page(open);
        if (!current) return;
        setPage(found);
        if (found.status === "new") timer = window.setTimeout(() => void look(), LOOKING);
      } catch {
        if (current) setPage(null);
      }
    };
    void look();
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [open, state]);

  const next = useMemo(() => {
    const numbers = desk.pages
      .map((p) => Number(p.record["invoice_number"]))
      .filter((n) => n >= FIRST_BILL && n < 90_000);
    return Math.max(8, sent, ...numbers.map((n) => n - FIRST_BILL + 1));
  }, [desk.pages, sent]);

  const printed = new Set(
    desk.pages.filter((p) => p.program === "gnucash").map((p) => String(p.record["invoice_number"] ?? "")),
  );
  // Only what the agents did since this page came out of the printer.
  const agents = page
    ? desk.events.filter(
        (e) => e.at >= page.received && e.page === null && !["person", "typist", "bridge"].includes(e.who),
      )
    : [];
  const showAgents = agents.length > 0 && page?.status !== "filed";

  const printOne = (work: () => Promise<{ page: number }>) =>
    act(async () => {
      const { page: id } = await work();
      onOpen(id);
      await watch();
    });

  return (
    <div className="desk">
      <Banner colour="canary">
        <h1>Print something</h1>
        <p className="lead">Then change the page on its way to the printer, and see whether it is still filed.</p>
      </Banner>

      <div className="window">
        <section className="machine" aria-label="The old program">
          <div className="switch" role="tablist" aria-label="Choose a program">
            <button role="tab" aria-selected={program === "medibill"} onClick={() => onProgram("medibill")}>
              MediBill
            </button>
            <button role="tab" aria-selected={program === "gnucash"} onClick={() => onProgram("gnucash")}>
              GnuCash
            </button>
            <button role="tab" aria-selected={program === "own"} onClick={() => onProgram("own")}>
              Your own
            </button>
          </div>
          {program === "medibill" ? (
            <OldProgram
              next={next}
              version={version}
              onUpdate={onUpdate}
              busy={busy}
              agentsOff={desk.agents_off}
              onPrint={(jobs) =>
                printOne(async () => {
                  let last = { page: 0 };
                  for (const job of jobs) last = await api.print("medibill", job);
                  setSent(next + jobs.length);
                  return last;
                })
              }
            />
          ) : program === "own" ? (
            <OwnFile agentsOff={desk.agents_off} busy={busy} onPrint={printOne} />
          ) : (
            <GnuCash program="gnucash" printed={printed} busy={busy} onPrint={printOne} />
          )}
        </section>

        <section className="paper-tray" aria-label="The printed page">
          <div className="mat">
            {page && open !== null ? (
              <>
                <div className="feed" key={page.id}>
                  <Sheet page={page} lit={lit} onLight={(words) => setLit(new Set(words))} />
                </div>
                <Legend />
              </>
            ) : (
              <div className="empty-tray">
                <p>The printer is waiting. Press Print in MediBill, or open one of the pages below.</p>
              </div>
            )}
          </div>
          {open !== null && showAgents && (
            <ol className="agents" aria-label="What the agents are doing">
              {agents.slice(0, 12).map((e) => (
                <li key={e.id}>
                  <strong>{e.who}</strong> {e.what}
                </li>
              ))}
            </ol>
          )}
        </section>

        {page && open !== null && (
          <>
            <Outcome page={page} desk={desk} act={act} busy={busy} />
            <Record page={page} lit={lit} onLight={(words) => setLit(new Set(words))} />
          </>
        )}
      </div>

      <nav className="stack" aria-label="Pages printed so far">
        <div className="stack-head">
          <h2>Printed so far</h2>
          {desk.filed.length > 0 && (
            <button onClick={() => download("records.csv", csvOf(desk.filed))}>
              Download {count(desk.filed.length, "record")} for Excel
            </button>
          )}
        </div>
        <ul>
          {desk.pages.map((p) => (
            <li key={p.id}>
              <button aria-current={p.id === open} onClick={() => onOpen(p.id)} className={`slip slip-${p.status}`}>
                <strong>{title(p)}</strong>
                <span>{who(p)}</span>
                <span className="slip-status">{STATUS[p.status]}</span>
              </button>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}
