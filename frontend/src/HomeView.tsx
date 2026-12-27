import { useState } from "react";
import type { PageDetail } from "./api.ts";
import { Banner } from "./Banner.tsx";
import recorded from "./example.json";
import { How } from "./How.tsx";
import { Record } from "./Outcome.tsx";
import { Legend, Sheet } from "./Sheet.tsx";

// A page that GhostAPI really read. It is kept here, so that this view needs no backend.
const EXAMPLE = recorded as PageDetail;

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

/** What GhostAPI is, for people who have not seen it before. */
export function HomeView() {
  const [lit, setLit] = useState<ReadonlySet<number>>(new Set());
  const light = (words: number[]) => setLit(new Set(words));

  return (
    <div className="home">
      <Banner colour="canary">
        <h1>
          This program has no API. <span>It can only print.</span>
        </h1>
        <p className="lead">
          So GhostAPI is its printer. It reads the page, accounts for every word on it and files the record. If a single
          word or sum does not fit, nothing is filed.
        </p>
        <p className="buttons">
          <a className="go go-first" href="#/desk">
            Print a page yourself
          </a>
          <a className="go" href="#/docs">
            Read the docs
          </a>
        </p>
      </Banner>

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

      <section className="band">
        <h2>How a page travels</h2>
        <ol className="steps">
          {STEPS.map(([name, text]) => (
            <li key={name}>
              <h3>{name}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ol>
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
            <tbody>
              {RESULTS.map(([name, ...numbers]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  {numbers.map((number, i) => (
                    <td key={i}>{number}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="aside">
          All three use the same model, gpt-oss-120b. Five earlier runs went worse, and what they showed was fixed
          before this one. Zero in one run is not a promise of zero.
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
