import type { PageSummary, Status } from "./api.ts";

/** What each state is called everywhere on the screen. */
export const STATUS: Record<Status, string> = {
  new: "Reading",
  learning: "Not read yet",
  held: "Held",
  proposed: "To confirm",
  filed: "Filed",
  repeat: "Already filed",
  skipped: "Not filed",
};

const PROGRAM: Record<string, string> = {
  medibill: "MediBill",
  gnucash: "GnuCash",
  acas: "ACAS",
  printer: "Network printer",
};

export const programName = (id: string) => PROGRAM[id] ?? id;

/** invoice_number becomes Invoice number. */
export function plainName(name: string): string {
  const text = name.replaceAll("_", " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function title(page: Pick<PageSummary, "id" | "record">): string {
  const number = page.record["invoice_number"];
  return typeof number === "string" && number ? number : `Page ${page.id}`;
}

export function who(page: Pick<PageSummary, "record">): string {
  const name = page.record["customer_name"];
  return typeof name === "string" ? name : "";
}

export function longDate(day: string): string {
  const options = { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" } as const;
  return new Date(`${day}T00:00:00Z`).toLocaleDateString("en-GB", options);
}

export const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
