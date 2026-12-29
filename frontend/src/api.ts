/** Everything the screen asks the backend for. */

export type Status = "new" | "learning" | "held" | "proposed" | "filed" | "repeat" | "skipped";
export type Action = "file" | "skip";
export type RecordValue = string | null | Record<string, string | null>[];

export interface Problem {
  kind: string;
  message: string;
  words: number[];
}

export interface PageSummary {
  id: number;
  program: string;
  received: string;
  status: Status;
  layout: number | null;
  record: Record<string, RecordValue>;
  problems: Problem[];
  decided_by: string;
}

export interface Word {
  id: number;
  text: string;
  x0: number;
  x1: number;
  y: number;
  size: number;
}

export interface Cell {
  name: string;
  kind: string;
  printed: string;
  words: number[];
  row: number | null;
  value: string | null;
  free_text: boolean;
}

export interface DeskEvent {
  id: number;
  at: string;
  who: string;
  what: string;
  page: number | null;
}

export interface PageDetail extends PageSummary {
  width: number;
  height: number;
  words: Word[];
  fixed: number[];
  cells: Cell[];
  dates: { printed: string; meanings: string[] }[];
  events: DeskEvent[];
}

export interface LayoutSummary {
  id: number;
  program: string;
  document: string;
  created: string;
  approved: number;
  trusted: 0 | 1;
  replaces: number | null;
  sources: number[];
  checks: number;
  retired: boolean;
}

export interface LayoutDetail extends LayoutSummary {
  laws: { form: string; says: string }[];
  protection: { name: string; tried: number; caught: number; how: string[] }[];
}

export interface Rule {
  id: number;
  statement: string;
  action: Action;
  page: number;
  active: 0 | 1;
  trial: { page: number; remark: string; before: Status; after: Status; origin: boolean; against_person: boolean }[];
}

export type Fault = "none" | "typing" | "saving" | "printer";

/** One line of a document, or the whole document, as it is sent to be entered. */
export type Wanted = Record<string, string | number>;
export type Invoice = Record<string, string | number | Wanted[]>;

/** Something that has to be entered into the old program. */
export interface Entry {
  id: number;
  key: string;
  wanted: Invoice;
  state: "saved" | "typing" | "final" | "doubt" | "done" | "person";
  number: string;
  tries: number;
  message: string;
  page: number | null;
}

/** How something is entered into the program at the terminal, if there is one. */
export interface Way {
  program: string;
  practising: boolean;
  can_practise: boolean;
  document?: string;
  approved?: 0 | 1;
  accounts?: Record<string, string> | null; // only in the demo
  example?: Invoice;
  links?: { page: Record<string, string[]>; line: Record<string, string[]> };
  always_typed?: Record<string, string>;
  most_lines?: number;
  steps?: number;
}

/** Where one value for the second program comes from: a printed value, one looked up in a list, or always the same. */
export interface Take {
  to: string;
  printed: string | null;
  table: string | null;
  always: string | null;
}

/** What goes from the paper of one program into the other. Values in lines begin with "lines.". */
export interface Bridge {
  source: string;
  target: string;
  learning: boolean;
  approved?: 0 | 1;
  plan?: {
    page: Take[];
    lines: Take[];
    sums: Record<string, string[]>;
    required: Record<string, string>;
    left_out: string[];
  };
}

/** A filed page that was brought to the second program, or the reason why it could not be. */
export interface Carried {
  entry: number;
  request: number | null;
  problem: string;
}

/** What the program showed, or a word about what happened between two screens. */
export type Frame = { at: number; note: string } | { at: number; lines: string[]; row: number; column: number };

export interface Desk {
  pages: PageSummary[];
  layouts: LayoutSummary[];
  rules: Rule[];
  tests: { id: number; page: number; expected: "go" | "stop"; why: string; passed: 0 | 1 }[];
  filed: {
    id: number;
    document: string;
    key: string;
    page: number;
    filed: string;
    record: Record<string, RecordValue>;
  }[];
  events: DeskEvent[];
  requests: Entry[];
  way: Way | null;
  bridge: Bridge | null;
  carried: Carried[];
  confirmations_needed: number;
  agent_tokens: number;
  learning: string[]; // programs whose pages agents are describing right now
  agents_off: string; // why agents cannot work now, or nothing
}

export interface Sample {
  name: string;
  number: string;
  customer: string;
  total: string;
  note: string;
  change: string;
}

export const BASE = (import.meta.env.VITE_GHOSTAPI_URL as string | undefined) ?? "";
const KEY = "ghostapi-desk";

export class Refused extends Error {}

let token = localStorage.getItem(KEY) ?? "";

export const currentToken = () => token;

async function call<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      ...options,
      headers: { authorization: `Bearer ${token}`, ...(options.headers as Record<string, string> | undefined) },
    });
  } catch {
    throw new Refused("GhostAPI cannot be reached. Check your connection and try again.");
  }
  // Everything GhostAPI says is JSON, so this is a web host or a proxy with nothing behind it.
  if (response.status !== 204 && !response.headers.get("content-type")?.includes("json"))
    throw new Refused("The server behind this page does not answer. The rest of the site works without it.");
  if (response.ok) return (response.status === 204 ? undefined : await response.json()) as T;
  const body = (await response.json().catch(() => ({}))) as { detail?: unknown };
  throw new Refused(typeof body.detail === "string" ? body.detail : `The request failed (${response.status}).`);
}

const send = <T>(path: string, body?: unknown, headers = {}) =>
  call<T>(path, {
    method: "POST",
    headers: { "content-type": "application/json", ...headers },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });

/** The program that is connected to be typed into, if there is one. Asking does not open a desk. */
export const typesInto = async () => (await call<{ types_into: string | null }>("/health")).types_into;

export async function openDesk(empty = false): Promise<void> {
  token = (await send<{ token: string }>(`/api/workspaces?empty=${empty}`)).token;
  localStorage.setItem(KEY, token);
}

/** The token in a link such as /#/open/TOKEN, which the server shows for the desk of its network printer. */
export const tokenIn = (hash: string) => /^#\/open\/([\w-]+)$/.exec(hash)?.[1] ?? "";

/** Use the desk that a link opens, or the one from the last visit if it still exists, or get a new one. */
export async function enter(): Promise<void> {
  const given = tokenIn(location.hash);
  if (given) {
    token = given;
    try {
      await desk();
    } catch {
      token = localStorage.getItem(KEY) ?? "";
      throw new Refused("This link opens no desk. The server may show a new link each time it starts.");
    }
    localStorage.setItem(KEY, given);
    history.replaceState(null, "", "#/desk"); // a token does not belong in the address bar
    return;
  }
  if (token) {
    try {
      await desk();
      return;
    } catch {
      token = "";
    }
  }
  await openDesk();
}

export const desk = () => call<Desk>("/api/state");
export const page = (id: number) => call<PageDetail>(`/api/pages/${id}`);
export const layout = (id: number) => call<LayoutDetail>(`/api/layouts/${id}`);
export const samples = (garage: boolean) => call<Sample[]>(`/api/samples?garage=${garage}`);
export const decide = (id: number, action: Action) => send<undefined>(`/api/pages/${id}/decision`, { action });
export const settleDate = (id: number, printed: string, meaning: string) =>
  send<undefined>(`/api/pages/${id}/date`, { printed, meaning });
export const suggestRule = (id: number, action: Action) => send<Rule>(`/api/pages/${id}/rule`, { action });
export const approveRule = (id: number) => send<undefined>(`/api/rules/${id}/approve`);
export const dropRule = (id: number) => call<undefined>(`/api/rules/${id}`, { method: "DELETE" });
export const runTests = () => send<{ failed: number; tests: number }>("/api/tests/run");
export const enterInvoice = (key: string, invoice: Invoice) =>
  send<{ request: number }>("/v1/invoice", invoice, { "idempotency-key": key });
export const armFault = (fault: Fault) => send<undefined>("/api/fault", { fault });
export const screens = (request: number, after: number) =>
  call<Frame[]>(`/api/requests/${request}/screens?after=${after}`);
export const lookAgain = (request: number) => send<undefined>(`/api/requests/${request}/again`);
export const practise = () => send<undefined>("/api/way/practise");
export const approveWay = () => send<undefined>("/api/way/approve");
export const learnBridge = () => send<undefined>("/api/bridge/learn");
export const approveBridge = () => send<undefined>("/api/bridge/approve");
export const carryAgain = (entry: number) => send<undefined>(`/api/carried/${entry}/again`);
export const get = (path: string) => call<unknown>(path);

export const print = (program: string, job: BodyInit) =>
  call<{ page: number }>(`/api/print/${program}`, {
    method: "POST",
    body: job,
    headers: { "content-type": "application/octet-stream" },
  });

export async function printSample(name: string, program: string): Promise<{ page: number }> {
  const response = await fetch(`${BASE}/api/samples/${name}`);
  if (!response.ok) throw new Refused("This invoice could not be opened.");
  return print(program, await response.blob());
}
