import { useState } from "react";
import * as api from "./api.ts";
import type { Desk } from "./api.ts";
import { Banner } from "./Banner.tsx";
import { programName } from "./words.ts";

export function ApiView({ desk }: { desk: Desk }) {
  const kinds = [...new Set(desk.filed.map((f) => f.document))];
  const newest = desk.filed[0];
  const slug = (document: string) => document.replaceAll(" ", "-");
  const paths = [
    ...kinds.map((k) => `/v1/${slug(k)}`),
    ...(newest ? [`/v1/${slug(newest.document)}/${encodeURIComponent(newest.key)}`] : []),
    "/v1/openapi.json",
  ];
  const [asked, setAsked] = useState("");
  const [answer, setAnswer] = useState("");

  async function ask(path: string) {
    setAsked(path);
    try {
      setAnswer(JSON.stringify(await api.get(path), null, 2));
    } catch (problem) {
      setAnswer(problem instanceof Error ? problem.message : "Something went wrong.");
    }
  }

  const origin = api.BASE || location.origin;
  const way = desk.way?.approved ? desk.way : null;
  const example = Object.fromEntries(Object.entries(way?.example ?? {}).filter(([name]) => name !== "reference"));
  return (
    <div className="plain">
      <Banner colour="blue">
        <h1>The API the old program never had</h1>
        <p className="lead">
          Each kind of document gets typed endpoints and an OpenAPI description, written from its learned layout. Every
          record says when it was printed. Paper cannot know what changed afterwards.
        </p>
      </Banner>
      <div className="window plain-body">
        <ul className="paths">
          {paths.map((path) => (
            <li key={path}>
              <button aria-pressed={asked === path} onClick={() => void ask(path)}>
                GET {path}
              </button>
            </li>
          ))}
        </ul>
        {asked && (
          <>
            <h2>Answer</h2>
            <pre className="answer">{answer}</pre>
            <h2>The same from your own terminal</h2>
            <pre>{`curl ${origin}${asked} \\\n  -H "Authorization: Bearer ${api.currentToken()}"`}</pre>
          </>
        )}
        {way?.document && (
          <>
            <h2>Enter one {way.document}</h2>
            <p>
              This types it into {programName(way.program)}. Send the same key again to ask how it went: it is never
              entered twice. <code>done</code> means that the program has printed it and the paper shows every value.
            </p>
            <pre>{`curl ${origin}/v1/${slug(way.document)} \\\n  -H "Authorization: Bearer ${api.currentToken()}" \\\n  -H "Idempotency-Key: order-70812" \\\n  --json '${JSON.stringify(example, null, 2)}'`}</pre>
          </>
        )}
        <h2>Let an AI agent do it</h2>
        <p>
          GhostAPI is also an MCP server. Each learned document is one search tool
          {way?.document && (
            <>
              , and <code>{`enter_${way.document.replaceAll(" ", "_")}`}</code> types into {programName(way.program)}
            </>
          )}
          . Every answer says how many pages are still held and therefore missing. In Claude Code, for example:
        </p>
        <pre>{`claude mcp add --transport http printed-records ${origin}/mcp/ \\\n  --header "Authorization: Bearer ${api.currentToken()}"`}</pre>
        <h2>Print to it from any computer</h2>
        <p>
          On your own machine GhostAPI is a network printer on port 9100. Add it in Windows, macOS or Linux as a generic
          printer and print from any program. Here, send the print job directly:
        </p>
        <pre>{`curl ${origin}/api/print/my-program \\\n  -H "Authorization: Bearer ${api.currentToken()}" \\\n  --data-binary @invoice.pdf`}</pre>
      </div>
    </div>
  );
}
