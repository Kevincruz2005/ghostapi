import { useEffect, useState } from "react";
import { type PageDetail, typesInto } from "./api.ts";
import { Banner } from "./Banner.tsx";
import entered from "./entered.json";
import recorded from "./example.json";
import { How } from "./How.tsx";
import { Record } from "./Outcome.tsx";
import { Legend, Sheet } from "./Sheet.tsx";
import { Terminal } from "./Terminal.tsx";
import type { Shown } from "./useReplay.ts";

// A page that GhostAPI really read. It is kept here, so that this view needs no backend.
const EXAMPLE = recorded as PageDetail;

// An invoice while GhostAPI really typed it into ACAS, and the page that ACAS printed after that.
const ENTERED = entered as { screen: Shown; page: PageDetail };

const TRIES = [
  [
    "Give orders to the AI",
    "On the desk, choose “Remark that gives orders to the AI” and print the bill. It is held for a person.",
    "#/desk",
    "Open the desk",
  ],
  [
    "Cut the line at the worst moment",
    "One click enters a real invoice, and the line drops right after the key that saves. GhostAPI asks ACAS what it has, and types nothing twice.",
    "#/enter/cut",
    "Enter one and cut the line",
  ],
  [
    "Use the API that nobody wrote",
    "It was made from what the agents learned. Ask for what was printed, or let an AI agent do it over MCP.",
    "#/api",
    "See the API",
  ],
] as const;

const STEPS = [
  ["Print", "The old program prints as it always did. GhostAPI is the network printer it prints to."],
  ["Learn", "Two agents describe the layout from the first three pages. A third one checks them by eye."],
  ["Check", "From then on code reads every page, and checks sums, dates and customers. Models only judge new remarks."],
  ["File or hold", "A page without any doubt is filed once. Any other page waits for a person, with the reason."],
] as const;

const RESULTS = [
  ["GhostAPI", "0", "0 of 480", "123", "0.18"],
  ["One model reads every page", "25", "15 of 480", "2,174", "3.5"],
  ["One model, then sum and customer checks", "9", "31 of 480", "2,174", "3.5"],
] as const;

const ENTERING = [
  ["GhostAPI", "48 of 48", "0", "0", "10"],
  ["The same model types alone", "16 of 48", "14", "197,864", "178"],
] as const;

function Rows({ of }: { of: readonly (readonly string[])[] }) {
  return (
    <tbody>
      {of.map(([name, ...numbers]) => (
        <tr key={name}>
          <th scope="row">{name}</th>
          {numbers.map((number, i) => (
            <td key={i}>{number}</td>
          ))}
        </tr>
      ))}
    </tbody>
  );
}

/** What GhostAPI is, for people who have not seen it before. */
export function HomeView() {
  const [lit, setLit] = useState<ReadonlySet<number>>(new Set());
  const [live, setLive] = useState(false);
  useEffect(() => {
    typesInto().then(
      (program) => setLive(program === "acas"),
      () => undefined, // without a backend this page still tells what GhostAPI is
    );
  }, []);
  const light = (words: number[]) => setLit(new Set(words));

  return (
    <div className="home">
      <Banner colour="canary">
        <h1>
          Old programs have no API. <span>GhostAPI gives them one.</span>
        </h1>
        <p className="lead">
          It reads what they print and types into their screens. Nothing in the program is changed, and nothing counts
          before the program’s own paper proves it.
        </p>
        <p className="buttons">
          <a className="go go-first" href="#/enter/now">
            Watch it type into a program from 1976
          </a>
          <a className="go" href="#/desk">
            Print a page yourself
          </a>
          <a className="go" href="#/docs">
            Read the docs
          </a>
        </p>
        <p className={`live ${live ? "live-on" : ""}`}>
          GhostAPI and the 1976 program are running live right now. Try them.
          <i aria-hidden="true" />
        </p>
      </Banner>

      <section
        className="window example entered"
        aria-label="An invoice that was typed in, and the paper that proves it"
      >
        <div>
          <h2>It types</h2>
          <p>
            GnuCash printed an invoice. GhostAPI enters it into ACAS, an accounting system in COBOL that goes back to
            1976. No AI model presses the keys. This one was saved from an earlier run.
          </p>
          <Terminal screen={ENTERED.screen} program="ACAS" />
        </div>
        <div>
          <h2>The paper decides</h2>
          <p>
            ACAS prints its own invoice, and only if that shows every value is it done. If the line drops, GhostAPI
            first asks ACAS what it has saved.
          </p>
          <div className="mat">
            <div className="feed">
              <Sheet page={ENTERED.page} lit={lit} onLight={light} />
            </div>
          </div>
        </div>
      </section>

      <section className="band">
        <h2>Try it in two minutes</h2>
        <ol className="steps tries">
          {TRIES.map(([name, text, link, label]) => (
            <li key={name}>
              <h3>{name}</h3>
              <p>{text}</p>
              <a href={link}>{label}</a>
            </li>
          ))}
        </ol>
      </section>

      <section className="band">
        <h2>48 invoices while things went wrong</h2>
        <p>
          Keys got lost or came twice, the line dropped, the printer lost the page. The file of ACAS itself was the
          judge, value by value. The same model, typing alone, got the same advice and more help.
        </p>
        <div className="lines-scroll">
          <table className="lines results">
            <thead>
              <tr>
                <td />
                <th scope="col">In the books once, all right</th>
                <th scope="col">Called done, but wrong or missing</th>
                <th scope="col">Tokens an invoice</th>
                <th scope="col">Seconds an invoice</th>
              </tr>
            </thead>
            <Rows of={ENTERING} />
          </table>
        </div>
        <ul className="facts">
          <li>
            <strong>615 of 615</strong> The line dropped, or GhostAPI was killed, after every single character it types.
            The invoice was in the books exactly once every time.
          </li>
          <li>
            <strong>48 of 48</strong> Other invoices came straight from GnuCash and went into ACAS through the same
            faults. Both papers agreed on every one.
          </li>
          <li>
            <strong>38 of 38</strong> Pages that were changed after printing were stopped. None of them got into ACAS.
          </li>
        </ul>
      </section>

      <section className="band">
        <h2>How a page is read</h2>
        <ol className="steps">
          {STEPS.map(([name, text]) => (
            <li key={name}>
              <h3>{name}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="window example" aria-label="A page and the record read from it">
        <div>
          <div className="mat">
            <div className="feed">
              <Sheet page={EXAMPLE} lit={lit} onLight={light} />
            </div>
            <Legend />
          </div>
        </div>
        <div>
          <p className="stamp stamp-filed">Filed</p>
          <Record page={EXAMPLE} lit={lit} onLight={light} />
        </div>
      </section>

      <How />

      <section className="band">
        <h2>1,200 pages it had never seen</h2>
        <p>
          GnuCash 5.17 printed them, a program this project did not write. Many were changed after printing: a total, a
          line amount, an added line, an unknown customer. A wrong post is a page that was filed although it should have
          been held, or filed with a wrong value.
        </p>
        <div className="lines-scroll">
          <table className="lines results">
            <thead>
              <tr>
                <td />
                <th scope="col">Wrong posts</th>
                <th scope="col">Good pages held</th>
                <th scope="col">Tokens a page</th>
                <th scope="col">Seconds a page</th>
              </tr>
            </thead>
            <Rows of={RESULTS} />
          </table>
        </div>
        <p className="aside">
          All three use the same model, gpt-oss-120b.{" "}
          <a href="https://github.com/Kevincruz2005/ghostapi/tree/main/benchmark">See how it was measured</a>.
        </p>
      </section>

      <section className="band ending">
        <h2>Try to get a wrong page past it</h2>
        <p>Change the total, slip in a line, or write a remark that gives orders to the AI.</p>
        <a className="go go-first" href="#/desk">
          Open the desk
        </a>
      </section>
    </div>
  );
}
