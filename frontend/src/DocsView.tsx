import { useEffect, type ReactNode } from "react";
import { Banner } from "./Banner.tsx";

const SETTINGS = [
  [
    "GHOSTAPI_LLM_BASE_URL",
    "Address of any service that speaks the OpenAI chat completions API with structured output",
  ],
  ["GHOSTAPI_LLM_API_KEY", "Its key"],
  ["GHOSTAPI_LLM_MODEL", "The model. GhostAPI was measured with gpt-oss-120b"],
  ["GHOSTAPI_TOKENS_PER_DAY", "What all desks together may use in a day. 5,000,000 if not set"],
  ["GHOSTAPI_PRINTER_PORT", "Where the network printer listens, usually 9100. Without it, pages come over HTTP only"],
  ["GHOSTAPI_PRINTER_HOST", "127.0.0.1 if not set, and 0.0.0.0 in the container"],
  [
    "GHOSTAPI_PRINTER_TOKEN",
    "Opens the desk of the network printer. Without it, the log shows a new one at every start",
  ],
  ["GHOSTAPI_TERMINAL", "Host and port of the terminal of your program, such as 192.168.1.30:2323"],
  ["GHOSTAPI_TASK", "The file that says what to learn to enter there"],
  ["GHOSTAPI_BRIDGE", "The file that says which program prints what is entered there"],
  ["GHOSTAPI_PROGRAM", "The name of that program. terminal if not set"],
  ["GHOSTAPI_CUSTOMERS", "A text file with one known customer on each line"],
  ["GHOSTAPI_DELIVER_TO", "Address that gets every filed record of the network printer"],
  ["GHOSTAPI_DELIVER_SECRET", "Signs those records. Needed as soon as there is an address"],
  ["GHOSTAPI_DATA", "The SQLite file with everything. /data/ghostapi.db in the container"],
] as const;

const SECTIONS: { id: string; title: string; body: ReactNode }[] = [
  {
    id: "start",
    title: "Start it",
    body: (
      <>
        <p>
          You only need Docker. Then open <code>http://localhost:8000</code>.
        </p>
        <pre>{`docker build -t ghostapi .
docker run -p 8000:8000 ghostapi`}</pre>
        <p>
          The desk you get there is for trying things out. It already knows two programs. A page with a new remark or a
          new layout waits, because only agents can judge or learn it.
        </p>
        <h3>With agents</h3>
        <p>
          They need a model service, such as gpt-oss-120b on Azure. Put its address and key into <code>.env</code>. This
          also opens the printer port and keeps your data:
        </p>
        <pre>{`cp .env.example .env
docker run --env-file .env -p 8000:8000 -p 9100:9100 -v ghostapi:/data ghostapi`}</pre>
      </>
    ),
  },
  {
    id: "printer",
    title: "Connect your program",
    body: (
      <>
        <p>
          To your program GhostAPI is a network printer on port 9100. It understands plain text with the control codes
          of line printers, PostScript and PDF.
        </p>
        <p>
          Choose a token, set it as <code>GHOSTAPI_PRINTER_TOKEN</code>, and open the desk of the printer at{" "}
          <code>http://localhost:8000/#/open/YOUR-TOKEN</code>. Then add the printer.
        </p>
        <h3>Windows, in PowerShell as administrator</h3>
        <pre>{`Add-PrinterPort -Name GhostAPI -PrinterHostAddress 192.168.1.20 -PortNumber 9100
Add-PrinterDriver -Name "Generic / Text Only"
Add-Printer -Name GhostAPI -DriverName "Generic / Text Only" -PortName GhostAPI`}</pre>
        <h3>Linux and macOS</h3>
        <pre>{`lpadmin -p GhostAPI -E -v socket://192.168.1.20:9100 \\
  -m drv:///sample.drv/generic.ppd`}</pre>
        <p>
          Use the address of the computer that runs GhostAPI. A printer asks nobody for a password, so whoever reaches
          the port can print. Keep it inside a network you trust.
        </p>
        <h3>Without a printer</h3>
        <p>
          Drop files that your program has printed on the <a href="#/desk">Desk</a>, under Your own, or send them over
          HTTP:
        </p>
        <pre>{`curl localhost:8000/api/print/my-program \\
  -H "Authorization: Bearer $TOKEN" --data-binary @bill.pdf`}</pre>
      </>
    ),
  },
  {
    id: "learning",
    title: "The first pages",
    body: (
      <>
        <p>
          Print three pages of the same kind. Agents then describe the layout, which takes about half a minute. After an
          update of your program they do so again by themselves, as soon as three pages no longer fit.
        </p>
        <p>
          A new layout does not file on its own yet. Confirm three pages that raise no other doubt, and it does. If the
          layout has an amount that nothing else on the page could confirm, it takes ten.
        </p>
        <p>
          A customer that GhostAPI does not know is confirmed once, by filing their page. A list of customers in{" "}
          <code>GHOSTAPI_CUSTOMERS</code> saves you that.
        </p>
      </>
    ),
  },
  {
    id: "held",
    title: "When a page is held",
    body: (
      <>
        <p>A page is filed only if nothing about it is in doubt. These are the usual reasons to hold one:</p>
        <ul className="bullets">
          <li>A word on it is neither part of the form nor a value.</li>
          <li>A sum that was right on the first pages is wrong on this one.</li>
          <li>A date such as 03/04/26 can still be two days. Your answer settles it for that program.</li>
          <li>The customer is new.</li>
          <li>A remark stops the page, leaves a doubt, or gives orders to a program.</li>
          <li>The same number was filed before with other values.</li>
        </ul>
        <p>
          You can file the page or not. If it was held for a remark, you can also decide for all remarks that mean the
          same. An agent then writes a rule and tries it on every earlier page. You see what it would change before you
          approve it, and it can never undo what a person decided.
        </p>
      </>
    ),
  },
  {
    id: "records",
    title: "Ask for records",
    body: (
      <>
        <p>
          On the Desk everything that was filed can be downloaded as a table for Excel. For programs, every kind of
          document gets its own address. The <a href="#/api">API view</a> shows yours, with your token filled in.
        </p>
        <pre>{`curl "localhost:8000/v1/invoice?invoice_date_from=2026-04-01&limit=10" \\
  -H "Authorization: Bearer $TOKEN"
curl localhost:8000/v1/invoice/48207 -H "Authorization: Bearer $TOKEN"
curl localhost:8000/v1/openapi.json -H "Authorization: Bearer $TOKEN"`}</pre>
        <p>
          Any field can be a filter and has to match exactly. For a date, <code>_from</code> and <code>_to</code> after
          its name give a range. A field that does not exist matches nothing. You get 50 records, or up to 200 with{" "}
          <code>limit</code>, and <code>count</code> says how many there are in all.
        </p>
        <p>
          Amounts are texts such as <code>"2539.68"</code>, so that no cent is lost. <code>as_printed_at</code> says
          when the page arrived. What changed in the old program after that is not on the paper.
        </p>
      </>
    ),
  },
  {
    id: "agents",
    title: "Let an AI agent ask",
    body: (
      <>
        <p>GhostAPI is an MCP server too. In Claude Code, for example:</p>
        <pre>{`claude mcp add --transport http printed-records http://localhost:8000/mcp/ \\
  --header "Authorization: Bearer $TOKEN"`}</pre>
        <p>
          The agent gets one search tool for each kind of document, such as <code>find_invoice</code>, and{" "}
          <code>list_pages_that_wait_for_a_person</code>. Every answer says how many pages are held and therefore
          missing. If GhostAPI has learned to enter something, there is also a tool such as <code>enter_invoice</code>.
        </p>
      </>
    ),
  },
  {
    id: "enter",
    title: "Enter something",
    body: (
      <>
        <p>
          If your program runs at a terminal, GhostAPI can also type into it. It needs a small server that opens the
          program for each connection, with 80 columns and 24 rows. The first line it gets says which books to open:{" "}
          <code>practice</code> for a copy, or <code>books</code> for the real ones.
        </p>
        <pre>{`#!/bin/sh
# door.sh, started by: socat TCP-LISTEN:2323,reuseaddr,fork EXEC:./door.sh,pty,setsid,ctty,rawer
IFS= read -r books
stty rows 24 cols 80
case $books in
  practice) cd /srv/practice-copy ;;
  books) cd /srv/books ;;
  *) exit 1 ;;
esac
last=/tmp/$books.pid # end a session whose line has dropped
[ -f "$last" ] && kill -KILL "$(cat "$last")" 2>/dev/null
echo $$ > "$last"
export BOOKS=$books TERM=linux
exec ./your-program`}</pre>
        <p>
          Keep the three lines that end the last session. After a dropped line GhostAPI looks up what was saved, and
          that answer only counts if nobody is still at work in the old session.
        </p>
        <p>
          What the program prints goes to port 9100 as before. A job from the copy has to begin with{" "}
          <code>{`<ESC>%-12345X@PJL JOB NAME="practice"`}</code> and a line break, so that it is never taken for a real
          document.
        </p>
        <p>
          A task file tells the agents what a colleague would tell a new one, and gives them some examples that the copy
          accepts. Its <code>reference</code> has to be a field of the program that is printed. GhostAPI writes a word
          there that no other entry has, and finds its own entries by it.
        </p>
        <pre>{`{
  "document": "invoice",
  "advice": "In the menu choose 1. Leave the discount as it is.",
  "again": "In the menu choose 2 and type the number.",
  "examples": [
    {"customer": "C101", "reference": "TEST-1", "date": "2026-12-14",
     "lines": [{"item": "Brake pads", "quantity": 2, "unit_price": "145.50"}]}
  ]
}`}</pre>
        <p>
          Five examples with different values and one to four lines work well. Open the desk of the printer, go to Enter
          and let the agents practise. Then read what they learned and approve it. From then on code does the typing:
        </p>
        <pre>{`curl localhost:8000/v1/invoice -H "Authorization: Bearer $TOKEN" \\
  -H "Idempotency-Key: order-70812" --json @invoice.json`}</pre>
        <p>
          Send the same key again to ask how it went, as often as you like. It is never entered twice. <code>done</code>{" "}
          means that the printout shows every value. If <code>waits_for_a_person</code> is true, the{" "}
          <code>message</code> says what to look at.
        </p>
      </>
    ),
  },
  {
    id: "connect",
    title: "Connect two programs",
    body: (
      <>
        <p>
          When GhostAPI can read what one program prints and can enter it into another one, it can do both in one go. A
          file in <code>GHOSTAPI_BRIDGE</code> names the program that prints, and gives lists for what the two programs
          call differently:
        </p>
        <pre>{`{
  "source": "printer",
  "document": "invoice",
  "tables": {
    "customers": {"Leena Novak": "C102007", "Asha Menon": "C106002"},
    "goods": {"Air filter": "FLT-AIR", "Wheel alignment": "WHL-ALN"}
  }
}`}</pre>
        <p>
          <code>printer</code> stands for everything that arrives at port 9100 without a name. Both programs may use
          that port, so what the second one prints has to begin with <code>{`<ESC>%-12345X@PJL JOB NAME="books"`}</code>{" "}
          and a line break.
        </p>
        <p>
          File three pages of the first program, go to Enter, and let an agent find out what goes where. Code enters
          some of them on the practice copy and compares the papers. You see what is carried, what is compared and what
          is left out, and approve it. It only counts for pages that are filed after that.
        </p>
        <p>
          A page is entered when it was filed, so a page that waits for a person is not. An invoice is done when both
          papers agree. Amounts may be off by one cent for each time that a program had to round.
        </p>
      </>
    ),
  },
  {
    id: "delivery",
    title: "Send records on",
    body: (
      <>
        <p>
          With <code>GHOSTAPI_DELIVER_TO</code> every filed record of the network printer is sent to another system as
          JSON. If that system is away or answers 408, 429 or 5xx, GhostAPI tries again until the record has arrived.
          Any other refusal is noted and not repeated.
        </p>
        <p>
          A record can arrive twice, always with the same <code>idempotency-key</code>. Check the signature over the
          body exactly as it came:
        </p>
        <pre>{`import hashlib, hmac

def is_from_ghostapi(secret: str, body: bytes, header: str) -> bool:
    """header is the value of x-ghostapi-signature"""
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest("sha256=" + expected, header)`}</pre>
      </>
    ),
  },
  {
    id: "settings",
    title: "Settings",
    body: (
      <dl className="settings">
        {SETTINGS.map(([name, text]) => (
          <div key={name}>
            <dt>
              <code>{name}</code>
            </dt>
            <dd>{text}</dd>
          </div>
        ))}
      </dl>
    ),
  },
  {
    id: "limits",
    title: "Limits",
    body: (
      <ul className="bullets">
        <li>It reads text, not pictures. A scan, or a page printed as an image, is refused.</li>
        <li>A table needs headings over its columns. A till receipt without them is not learned.</li>
        <li>One print job is one document. All its sheets are read as one long page.</li>
        <li>A print job can have 20 MB over the printer port and 2 MB over HTTP. A desk takes 200 pages over HTTP.</li>
        <li>
          Some values have nothing on the page to confirm them, such as an invoice number. If one is changed before it
          is printed, nobody can tell. <a href="#/layouts">What it learned</a> shows this for each value.
        </li>
        <li>
          It types into programs with a text screen of 80 by 24, not into windows. A value that is never printed cannot
          be proven, so a person looks at such an entry.
        </li>
        <li>Models judge remarks, and models can be wrong. What code has stopped, they cannot release.</li>
      </ul>
    ),
  },
];

export function DocsView({ part }: { part: string }) {
  useEffect(() => {
    if (part) document.getElementById(`docs-${part}`)?.scrollIntoView();
  }, [part]);

  return (
    <div className="plain">
      <Banner colour="lilac">
        <h1>From printer to data</h1>
        <p className="lead">How to start GhostAPI, connect a program that can only print, and use what it printed.</p>
      </Banner>
      <div className="window docs">
        <nav aria-label="On this page">
          <ul>
            {SECTIONS.map(({ id, title }) => (
              <li key={id}>
                <a href={`#/docs/${id}`} aria-current={part === id ? "location" : undefined}>
                  {title}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div>
          {SECTIONS.map(({ id, title, body }) => (
            <section key={id} id={`docs-${id}`}>
              <h2>{title}</h2>
              {body}
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
