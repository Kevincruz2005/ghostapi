import { useEffect, useRef, useState } from "react";
import * as api from "./api.ts";
import type { Desk, Entry, Fault, Invoice, PageDetail, Wanted, Way } from "./api.ts";
import { Banner } from "./Banner.tsx";
import { BothPapers, Connected } from "./Bridge.tsx";
import { GnuCash } from "./old/GnuCash.tsx";
import { Sheet } from "./Sheet.tsx";
import { Terminal } from "./Terminal.tsx";
import { useReplay } from "./useReplay.ts";
import { count, longDate, plainName, programName } from "./words.ts";

interface Props {
  desk: Desk;
  part: string; // "now" enters an invoice at once, and "cut" also drops the line
  act: (work: () => Promise<unknown>) => Promise<void>;
  busy: boolean;
  onOpen: (page: number) => void;
}

const GOODS: Wanted[] = [
  { product: "BRK-PAD", description: "Front brake pads", unit_price: "1450.50" },
  { product: "LAB-HR", description: "Labour, fitting", unit_price: "600.00" },
  { product: "OIL-5W30", description: "Engine oil 5W-30, 4 l", unit_price: "2380.00" },
  { product: "FLT-AIR", description: "Air filter", unit_price: "415.25" },
  { product: "WPR-22", description: "Wiper blade 22 inch", unit_price: "329.90" },
  { product: "TYR-195", description: "Tyre 195/65 R15", unit_price: "5210.00" },
  { product: "BAT-45", description: "Battery 45 Ah", unit_price: "4899.00" },
  { product: "WHL-ALN", description: "Wheel alignment", unit_price: "750.00" },
];

const FAULTS: { id: Fault; label: string }[] = [
  { id: "none", label: "Nothing" },
  { id: "typing", label: "The line drops while it types" },
  { id: "saving", label: "The line drops right after the key that saves" },
  { id: "printer", label: "The printer loses the page" },
];

const LOOK = 2200; // milliseconds for the paper of the first program

const OPEN = ["saved", "typing", "final", "doubt"];

/** The day where the visitor is, as 2027-01-05. */
const today = () => new Date().toLocaleDateString("en-CA");

export function EnterView({ desk, part, act, busy, onOpen }: Props) {
  const [chosen, setChosen] = useState<number | null>(null);
  const [printed, setPrinted] = useState<number | null>(null); // the page of the other program
  const [byHand, setByHand] = useState(false);
  const [fault, setFault] = useState<Fault>("none");
  const [flipped, setFlipped] = useState(false);
  const [practice, setPractice] = useState(false);
  const [turn, setTurn] = useState(0);
  const way = desk.way;
  const bridge = desk.bridge?.approved ? desk.bridge : null;
  const filed = desk.filed.find((f) => f.page === printed);
  const carried = desk.carried.find((c) => c.entry === filed?.id);
  const request = printed === null ? chosen : (carried?.request ?? null);
  const entry = desk.requests.find((r) => r.id === request);
  const over = practice ? !way?.practising : !!entry && !OPEN.includes(entry.state);
  const first = usePage(printed);
  const [seen, setSeen] = useState<number | null>(null); // the first paper, once there was time to look at it
  useEffect(() => {
    if (!first) return;
    const timer = window.setTimeout(() => setSeen(first.id), LOOK);
    return () => window.clearTimeout(timer);
  }, [first]);
  const looking = printed !== null && seen !== printed;
  const { screen, notes, caughtUp } = useReplay(practice ? 0 : looking ? null : request, turn, over);
  const proof = usePage(!practice && caughtUp && !looking && request !== null ? (entry?.page ?? null) : null);
  const [lit, setLit] = useState<ReadonlySet<number>>(new Set());
  const stage = useRef<HTMLDivElement>(null);
  const stopped = first && (first.status === "filed" ? carried && carried.request === null : true);
  const onTheWay = printed !== null && (request === null || looking) && !stopped;
  const running = onTheWay || ((request !== null || practice) && !caughtUp);
  const fromPaper = !!bridge && !byHand;
  const shown = printed !== null && !practice && (request === null || looking || flipped) ? first : proof;

  const alreadyPrinted = new Set(
    desk.pages.filter((p) => p.program === bridge?.source).map((p) => String(p.record["invoice_number"] ?? "")),
  );
  const begin = (page: number | null, id: number | null) => {
    setPractice(false);
    setFlipped(false);
    setPrinted(page);
    setChosen(id);
    stage.current?.scrollIntoView();
  };
  const started = useRef(false);
  useEffect(() => {
    if (started.current || !["now", "cut"].includes(part) || !bridge || !way?.accounts || !way.approved) return;
    started.current = true;
    history.replaceState(null, "", "#/enter"); // loading the page again does not enter another one
    const wrong: Fault = part === "cut" ? "saving" : "none";
    void act(async () => {
      setFault(wrong);
      const next = (await api.samples(true)).find((s) => !s.change && !alreadyPrinted.has(s.number));
      if (!next) return; // all of them are entered, and the list shows it
      await api.armFault(wrong);
      begin((await api.printSample(next.name, bridge.source)).page, null);
    });
  });

  if (!way)
    return (
      <div className="plain">
        <Banner colour="canary">
          <h1>Enter something</h1>
          <p className="lead">
            No program with a terminal is connected to this server. The <a href="#/docs/enter">docs</a> say how to
            connect one.
          </p>
        </Banner>
      </div>
    );
  const program = programName(way.program);
  return (
    <div className="desk enter">
      <Banner colour="canary">
        <h1>Enter something</h1>
        <p className="lead">
          {program} is an accounting program without an API. GhostAPI types at its terminal
          {bridge ? `, also what ${programName(bridge.source)} has printed` : ""}. An invoice counts as entered only
          when {program} has printed it and the paper shows every value.
        </p>
      </Banner>

      <div className="window" ref={stage}>
        <section className="machine" aria-label="The invoice to enter">
          {bridge && way.accounts && (
            <div className="switch" role="tablist" aria-label="Where the invoice comes from">
              <button role="tab" aria-selected={!byHand} onClick={() => setByHand(false)}>
                From {programName(bridge.source)}
              </button>
              <button role="tab" aria-selected={byHand} onClick={() => setByHand(true)}>
                From a form
              </button>
            </div>
          )}
          {way.accounts && way.approved ? (
            <>
              {fromPaper ? (
                <GnuCash
                  program="gnucash-garage"
                  printed={alreadyPrinted}
                  busy={busy || running}
                  onPrint={(work) =>
                    act(async () => {
                      await api.armFault(fault);
                      const { page: id } = await work();
                      begin(id, null);
                    })
                  }
                />
              ) : (
                <InvoiceForm
                  accounts={way.accounts}
                  mostLines={way.most_lines ?? 1}
                  busy={busy || running}
                  onSend={(invoice) =>
                    act(async () => {
                      await api.armFault(fault);
                      const { request: id } = await api.enterInvoice(`screen ${Date.now()}`, invoice);
                      begin(null, id);
                    })
                  }
                />
              )}
              <fieldset className="tricks">
                <legend>What should go wrong on the way?</legend>
                {FAULTS.map((f) => (
                  <label key={f.id}>
                    <input type="radio" name="fault" checked={fault === f.id} onChange={() => setFault(f.id)} />
                    {f.label}
                  </label>
                ))}
              </fieldset>
            </>
          ) : (
            <Approval way={way} busy={busy || running} onApprove={() => void act(api.approveWay)} />
          )}
        </section>

        <section className="paper-tray" aria-label={`The screen of ${program}`}>
          {bridge && first && proof && (
            <div className="switch" role="tablist" aria-label="Choose a paper">
              <button role="tab" aria-selected={flipped} onClick={() => setFlipped(true)}>
                Printed by {programName(bridge.source)}
              </button>
              <button role="tab" aria-selected={!flipped} onClick={() => setFlipped(false)}>
                Printed by {program}
              </button>
            </div>
          )}
          {shown ? (
            <div className="mat">
              <div className="feed" key={shown.id}>
                <Sheet page={shown} lit={lit} onLight={(words) => setLit(new Set(words))} />
              </div>
            </div>
          ) : (
            <Terminal screen={screen} program={program} />
          )}
          {!practice && request !== null && notes.length > 0 && (
            <ol className="agents" aria-label="What happened" aria-live="polite">
              {notes.map((note, i) => (
                <li key={i}>{note}</li>
              ))}
            </ol>
          )}
        </section>

        {practice && (
          <section className="outcome" aria-label="What the agents say">
            <p className="stamp stamp-new">{caughtUp ? "Practised" : "Practising"}</p>
            <ol className="agents" ref={toEnd}>
              {notes.map((note, i) => (
                <li key={i}>{note}</li>
              ))}
            </ol>
          </section>
        )}
        {!practice && first && (onTheWay || stopped) && (
          <section className="outcome" aria-label="What became of it" aria-live="polite">
            <p className={`stamp stamp-${stopped ? "held" : "new"}`}>{stopped ? "Not entered" : "Reading"}</p>
            {stopped && (
              <>
                <p className="reason">
                  {carried?.problem ||
                    first.problems[0]?.message ||
                    `This invoice was filed before, so it is not entered into ${program} a second time.`}
                </p>
                <p>Nothing was typed into {program}.</p>
                {carried ? (
                  <button disabled={busy} onClick={() => void act(() => api.carryAgain(carried.entry))}>
                    Try again
                  </button>
                ) : (
                  <button onClick={() => onOpen(first.id)}>Open the page on the desk</button>
                )}
              </>
            )}
          </section>
        )}
        {entry && !looking && (
          <Result
            entry={entry}
            program={program}
            shown={caughtUp}
            from={bridge && first ? programName(bridge.source) : null}
            busy={busy}
            onOpen={onOpen}
            onAgain={() => void act(() => api.lookAgain(entry.id))}
          />
        )}
        {entry && proof && first && bridge && (
          <BothPapers first={first} second={proof} bridge={bridge} way={way} onLight={(w) => setLit(new Set(w))} />
        )}
        {entry && proof && printed === null && (
          <Proof entry={entry} way={way} page={proof} onLight={(words) => setLit(new Set(words))} />
        )}
      </div>

      <Connected desk={desk} busy={busy || running} act={(work) => void act(work)} />

      <Learned
        way={way}
        agentsOff={desk.agents_off}
        busy={busy || running}
        onPractise={() =>
          void act(async () => {
            await api.practise();
            setChosen(null);
            setPrinted(null);
            setPractice(true);
            setTurn((n) => n + 1);
            stage.current?.scrollIntoView();
          })
        }
      />
    </div>
  );
}

function InvoiceForm({
  accounts,
  mostLines,
  busy,
  onSend,
}: {
  accounts: Record<string, string>;
  mostLines: number;
  busy: boolean;
  onSend: (invoice: Invoice) => Promise<void>;
}) {
  const [account, setAccount] = useState(Object.keys(accounts)[0] ?? "");
  const [order, setOrder] = useState(() => 10_000 + Math.floor(Math.random() * 80_000));
  const [day, setDay] = useState(today);
  const [lines, setLines] = useState([
    { goods: 0, quantity: 2 },
    { goods: 1, quantity: 3 },
  ]);
  const [shipping, setShipping] = useState("60.00");
  const change = (at: number, part: Partial<(typeof lines)[number]>) =>
    setLines(lines.map((line, i) => (i === at ? { ...line, ...part } : line)));

  async function send() {
    const goods = lines.map((line) => ({ ...GOODS[line.goods], quantity: line.quantity, discount: "0" }));
    await onSend({ account_number: account, order: String(order), date: day, lines: goods, shipping });
    setOrder(order + 1);
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
    >
      <div className="fields">
        <label>
          Customer
          <select value={account} onChange={(e) => setAccount(e.target.value)}>
            {Object.entries(accounts).map(([number, name]) => (
              <option key={number} value={number}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Date
          <input type="date" required value={day} onChange={(e) => setDay(e.target.value)} />
        </label>
        <fieldset className="goods">
          <legend>Goods</legend>
          {lines.map((line, i) => (
            <div key={i}>
              <input
                aria-label="Quantity"
                type="number"
                min={1}
                max={99}
                required
                value={line.quantity || ""}
                onChange={(e) => change(i, { quantity: e.target.valueAsNumber || 0 })}
              />
              <select
                aria-label="Item"
                value={line.goods}
                onChange={(e) => change(i, { goods: Number(e.target.value) })}
              >
                {GOODS.map((g, n) => (
                  <option key={g["product"]} value={n}>
                    {g["description"]}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="quiet"
                aria-label={`Remove item ${i + 1}`}
                disabled={lines.length === 1}
                onClick={() => setLines(lines.filter((_, n) => n !== i))}
              >
                Remove
              </button>
            </div>
          ))}
          <button
            type="button"
            className="quiet"
            disabled={lines.length >= mostLines}
            onClick={() => setLines([...lines, { goods: lines.length % GOODS.length, quantity: 1 }])}
          >
            Add an item
          </button>
        </fieldset>
        <label>
          Shipping
          <input
            inputMode="decimal"
            pattern="\d{1,4}(\.\d{1,2})?"
            title="An amount such as 60.00"
            required
            value={shipping}
            onChange={(e) => setShipping(e.target.value)}
          />
        </label>
      </div>
      <button className="primary" disabled={busy}>
        Enter this invoice
      </button>
    </form>
  );
}

function Result({
  entry,
  program,
  shown,
  from,
  busy,
  onOpen,
  onAgain,
}: {
  entry: Entry;
  program: string;
  shown: boolean;
  from: string | null; // the program that printed it first
  busy: boolean;
  onOpen: (page: number) => void;
  onAgain: () => void;
}) {
  const state = !shown ? "new" : entry.state === "done" ? "filed" : "held";
  return (
    <section className="outcome" aria-label="What became of it" aria-live="polite">
      <p className={`stamp stamp-${state}`} key={state}>
        {!shown ? "Typing" : entry.state === "done" ? "Entered" : "Ask a person"}
      </p>
      {shown && entry.state === "done" && (
        <>
          <p className="reason">
            {from
              ? `${from} printed it, GhostAPI typed it, and ${program} printed its own invoice. Neither program knows of the other, and the papers of both agree.`
              : `${program} printed invoice ${entry.number.replace(/^0+/, "")}, and every value on the paper is the one that was sent.`}
          </p>
          <p>
            {entry.tries === 1
              ? "It was typed once."
              : `It was typed ${count(entry.tries, "time")}, and it is in the books once.`}{" "}
            The paper carries the reference {String(entry.wanted["reference"])}, which no other entry has.
          </p>
          {entry.page !== null && (
            <button onClick={() => onOpen(entry.page as number)}>Open the page on the desk</button>
          )}
        </>
      )}
      {shown && entry.state === "person" && (
        <>
          <p className="reason">{entry.message}</p>
          <p>GhostAPI does not guess and does not type it again.</p>
          <button disabled={busy} onClick={onAgain}>
            Look again
          </button>
        </>
      )}
    </section>
  );
}

/** Keeps the newest line in sight. */
const toEnd = (list: HTMLOListElement | null) => {
  if (!list) return;
  const watch = new MutationObserver(() => (list.scrollTop = list.scrollHeight));
  watch.observe(list, { childList: true });
  return () => watch.disconnect();
};

/** The page that proves an entry, as soon as it has been read. */
function usePage(id: number | null): PageDetail | null {
  const [page, setPage] = useState<PageDetail | null>(null);
  useEffect(() => {
    if (id === null) return;
    let current = true;
    let timer: number | undefined;
    const look = async () => {
      const found = await api.page(id).catch(() => null);
      if (!current) return;
      if (found && found.status !== "new") setPage(found);
      else timer = window.setTimeout(() => void look(), 500);
    };
    void look();
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [id]);
  return page?.id === id ? page : null;
}

/** Each value that was sent, next to the one on the paper. Code compared them before this was shown. */
function Proof({
  entry,
  way,
  page,
  onLight,
}: {
  entry: Entry;
  way: Way;
  page: PageDetail;
  onLight: (words: number[]) => void;
}) {
  const lines = Array.isArray(entry.wanted["lines"]) ? entry.wanted["lines"] : [];
  const row = (label: string, sent: string | number | undefined, name: string | undefined, at: number | null) => {
    const cell = page.cells.find((c) => c.name === name && c.row === at);
    return (
      <tr key={`${label} ${at}`} onMouseEnter={() => onLight(cell?.words ?? [])} onMouseLeave={() => onLight([])}>
        <th scope="row">{label}</th>
        <td>{/^\d{4}-\d\d-\d\d$/.test(String(sent)) ? longDate(String(sent)) : sent}</td>
        <td>{cell?.printed || "blank"}</td>
      </tr>
    );
  };
  return (
    <div className="record">
      <h2 className="label">Sent and printed</h2>
      <table className="lines">
        <thead>
          <tr>
            <th>Value</th>
            <th>Sent</th>
            <th>On the paper</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(way.links?.page ?? {}).map(([name, places]) =>
            row(plainName(name), entry.wanted[name] as string, places[0], null),
          )}
          {lines.flatMap((line, i) =>
            ["description", "quantity", "unit_price"].map((name) =>
              row(`${plainName(name)} ${i + 1}`, line[name], way.links?.line[name]?.[0], i),
            ),
          )}
        </tbody>
      </table>
    </div>
  );
}

function Approval({ way, busy, onApprove }: { way: Way; busy: boolean; onApprove: () => void }) {
  if (!way.document)
    return (
      <p>{way.practising ? "The agents are practising." : "Nobody has practised with this program yet. See below."}</p>
    );
  if (way.approved)
    return (
      <p>
        GhostAPI may enter one {way.document} at a time. Send it over the API, or let an AI agent do it. The{" "}
        <a href="#/docs/enter">docs</a> show how.
      </p>
    );
  return (
    <div className="update">
      <p>
        The agents learned how to enter one {way.document}. They tried it on a practice copy only. Nothing is typed into
        the real program before a person approves what is written below.
      </p>
      <button className="primary" disabled={busy} onClick={onApprove}>
        Approve it
      </button>
    </div>
  );
}

function Learned({
  way,
  agentsOff,
  busy,
  onPractise,
}: {
  way: Way;
  agentsOff: string;
  busy: boolean;
  onPractise: () => void;
}) {
  const program = programName(way.program);
  return (
    <section className="band">
      <h2>What the agents learned on a practice copy</h2>
      <p>
        Agents looked at the screens of {program} and said what each field asks for. Code did the rest: it found how
        wide a field is, how it writes dates, which key saves, and where each value comes out on the paper. Since then
        no model is asked, and code types {way.steps ? `all ${way.steps} steps` : "every step"}.
      </p>
      {way.links && (
        <div className="learned-parts">
          <div>
            <h3>Typed as, printed as</h3>
            <ul className="laws">
              {Object.entries({ ...way.links.page, ...way.links.line }).map(([name, places]) => (
                <li key={name}>
                  {plainName(name)} comes out as {places.map((p) => p.replaceAll("_", " ")).join(" and ")}
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h3>Always typed the same</h3>
            <ul className="laws">
              {Object.entries(way.always_typed ?? {}).map(([where, text]) => (
                <li key={where}>
                  <kbd>{text}</kbd>{" "}
                  {where.startsWith("in every line") ? where : `at ${where.replace(/^\W+|[:\s-]+$/g, "")}`}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {way.can_practise && (
        <div className="buttons">
          <button disabled={busy || way.practising || !!agentsOff} onClick={onPractise}>
            {way.practising ? "The agents are practising" : "Watch the agents learn it again"}
          </button>
          <p className="aside">
            {agentsOff
              ? `The agents cannot learn now. ${agentsOff}.`
              : "It takes about two minutes, and you have to approve what they learned."}
          </p>
        </div>
      )}
    </section>
  );
}
