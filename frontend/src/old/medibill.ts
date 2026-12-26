/**
 * MediBill: a stand-in for a clinic's billing program from the nineties.
 * It has no export and no API. All it can do is send text to a line printer.
 */

export interface Item {
  quantity: number;
  treatment: string;
  price: number;
}

export interface Bill {
  number: string;
  patient: string;
  date: string; // YYYY-MM-DD
  reference: string;
  items: Item[];
  remark: string;
}

/** Things a careless or dishonest person, or an update, could change on the way to the printer. */
export interface Tricks {
  total?: number;
  extraLine?: Item;
  stamp?: string;
}

export type Version = "3.1" | "4.0";

const WIDTH = 78;
const TAX = 0.1;

const cents = (value: number) => Math.round(value * 100 + Number.EPSILON) / 100;
const money = (value: number) => value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function sums(items: Item[]) {
  const subtotal = cents(items.reduce((sum, item) => sum + cents(item.quantity * item.price), 0));
  const tax = cents(subtotal * TAX);
  return { subtotal, tax, total: cents(subtotal + tax) };
}

export function dueDate(date: string): string {
  const due = new Date(`${date}T00:00:00Z`);
  due.setUTCDate(due.getUTCDate() + 30);
  return due.toISOString().slice(0, 10);
}

function oldDate(date: string): string {
  const [year, month, day] = date.split("-");
  return `${day}/${month}/${year}`;
}

function newDate(date: string): string {
  const month = new Date(`${date}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", timeZone: "UTC" });
  return `${date.slice(8)}-${month}-${date.slice(0, 4)}`;
}

/** Put texts at fixed columns of one print line. Negative columns end there instead of starting there. */
function row(...parts: [column: number, text: string][]): string {
  let line = "";
  for (const [column, text] of parts) {
    const start = column < 0 ? -column - text.length : column;
    line = line.padEnd(Math.max(start, line.length ? line.length + 1 : 0)) + text;
  }
  return line;
}

function version3(bill: Bill, tricks: Tricks): string[] {
  const { subtotal, tax, total } = sums(bill.items);
  const items = tricks.extraLine ? [...bill.items, tricks.extraLine] : bill.items;
  return [
    row([1, "HARBOUR ROAD CLINIC"], [-WIDTH, "INVOICE"]),
    row([1, "12 Harbour Road, Kochi 682001"]),
    row([1, tricks.stamp ?? ""]),
    row([1, "Patient"], [11, bill.patient], [54, "Number"], [-WIDTH, bill.number]),
    row([1, "Reference"], [11, bill.reference], [54, "Date"], [-WIDTH, oldDate(bill.date)]),
    row([54, "Due"], [-WIDTH, oldDate(dueDate(bill.date))]),
    "",
    row([-6, "Qty"], [9, "Treatment"], [-60, "Price"], [-WIDTH, "Amount"]),
    ` ${"-".repeat(WIDTH - 1)}`,
    ...items.map((item) =>
      row(
        [-6, String(item.quantity)],
        [9, item.treatment],
        [-60, money(item.price)],
        [-WIDTH, money(cents(item.quantity * item.price))],
      ),
    ),
    "",
    row([54, "Subtotal"], [-WIDTH, money(subtotal)]),
    row([54, "Tax"], [-WIDTH, money(tax)]),
    row([54, "TOTAL"], [-WIDTH, money(tricks.total ?? total)]),
    "",
    ...(bill.remark ? [row([1, "Remarks"], [11, bill.remark]), ""] : []),
    row([1, "Please pay within 30 days. Thank you."]),
  ];
}

/** The update renames things, moves them and writes dates another way, as updates do. */
function version4(bill: Bill, tricks: Tricks): string[] {
  const { subtotal, tax, total } = sums(bill.items);
  const items = tricks.extraLine ? [...bill.items, tricks.extraLine] : bill.items;
  return [
    row([1, "Harbour Road Clinic"], [48, "Tax invoice"], [-WIDTH, bill.number]),
    row([1, tricks.stamp ?? ""]),
    row([1, "Bill to:"], [12, bill.patient], [48, "Issued:"], [-WIDTH, newDate(bill.date)]),
    row([1, "Your ref:"], [12, bill.reference], [48, "Pay by:"], [-WIDTH, newDate(dueDate(bill.date))]),
    "",
    row([1, "Service"], [-46, "Unit price"], [-58, "Units"], [-WIDTH, "Line total"]),
    ` ${"=".repeat(WIDTH - 1)}`,
    ...items.map((item) =>
      row(
        [1, item.treatment],
        [-46, money(item.price)],
        [-58, String(item.quantity)],
        [-WIDTH, money(cents(item.quantity * item.price))],
      ),
    ),
    "",
    row([48, "Net"], [-WIDTH, money(subtotal)]),
    row([48, "Tax"], [-WIDTH, money(tax)]),
    row([48, "To pay"], [-WIDTH, money(tricks.total ?? total)]),
    "",
    ...(bill.remark ? [row([1, "Note:"], [12, bill.remark]), ""] : []),
    row([1, "Thank you for choosing our clinic."]),
  ];
}

/** The bytes MediBill sends to its printer: reset, text with DOS line ends, form feed. */
export function print(bill: Bill, version: Version = "3.1", tricks: Tricks = {}): string {
  const lines = version === "3.1" ? version3(bill, tricks) : version4(bill, tricks);
  return `\x1b@${lines.map((line) => line.trimEnd()).join("\r\n")}\r\n\f`;
}
