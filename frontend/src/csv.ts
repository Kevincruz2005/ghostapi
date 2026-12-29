import type { Desk, RecordValue } from "./api.ts";

type Row = Record<string, string>;

/** Paper is not to be trusted: a spreadsheet would run a text that begins like a formula. */
const safe = (text: string) => (/^[=+@\t\r-]/.test(text) && !/^-?[\d.,]+%?$/.test(text) ? `'${text}` : text);
const cell = (text: string) => (/[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text);

function plain(record: Record<string, RecordValue>, before = ""): Row {
  const values = Object.entries(record).filter(([, value]) => !Array.isArray(value));
  return Object.fromEntries(values.map(([name, value]) => [before + name, value === null ? "" : String(value)]));
}

/** Everything that was filed, with one row for each line of a document. */
export function csvOf(filed: Desk["filed"]): string {
  const rows = filed.flatMap(({ document, record }) => {
    const whole: Row = { document, ...plain(record) };
    const lines = Array.isArray(record["lines"]) ? record["lines"] : [];
    return lines.length ? lines.map((line) => ({ ...whole, ...plain(line, "line_") })) : [whole];
  });
  const names = [...new Set(rows.flatMap((row) => Object.keys(row)))];
  // Lines last, whichever document came first.
  names.sort((a, b) => Number(a.startsWith("line_")) - Number(b.startsWith("line_")));
  return [names, ...rows.map((row) => names.map((name) => safe(row[name] ?? "")))]
    .map((row) => row.map(cell).join(",") + "\r\n")
    .join("");
}

export function download(name: string, text: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff", text], { type: "text/csv" })); // the mark tells Excel it is UTF-8
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}
