import { expect, test } from "vitest";
import { bill } from "./bills.ts";
import { dueDate, print, sums, type Bill } from "./medibill.ts";

const example: Bill = {
  number: "48208",
  patient: "Asha Menon",
  date: "2026-01-31",
  reference: "PO 331/20",
  items: [
    { quantity: 3, treatment: "Blood panel (CBC)", price: 42.75 },
    { quantity: 12, treatment: "Dressing pack", price: 4.2 },
  ],
  remark: "",
};

test("sums are rounded to cents the way a till does it", () => {
  expect(sums(example.items)).toEqual({ subtotal: 178.65, tax: 17.87, total: 196.52 });
});

test("the due date is thirty days later, across the end of a month", () => {
  expect(dueDate("2026-01-31")).toBe("2026-03-02");
});

test("the printer gets a reset, DOS line ends and a form feed", () => {
  const job = print(example);
  expect(job.startsWith("\x1b@")).toBe(true);
  expect(job.endsWith("\r\n\f")).toBe(true);
  expect(job).toMatch(/TOTAL +196\.52\r\n/);
});

test("columns end at the same place on every line", () => {
  const lines = print(example).split("\r\n");
  const ends = lines.filter((line) => /(CBC|Dressing|TOTAL|Tax)/.test(line)).map((line) => line.length);
  expect(new Set(ends).size).toBe(1);
});

test("a trick changes only what is printed, not the sums below it", () => {
  const extra = { quantity: 1, treatment: "Service fee", price: 75 };
  const job = print(example, "3.1", { extraLine: extra });
  expect(job).toContain("Service fee");
  expect(job).toMatch(/TOTAL +196\.52/);
});

test("the update writes dates another way", () => {
  expect(print(example, "4.0")).toContain("31-Jan-2026");
});

test("the same number always gives the same bill, with a valid date", () => {
  for (let n = 0; n < 200; n++) {
    expect(bill(n)).toEqual(bill(n));
    expect(Number.isNaN(Date.parse(bill(n).date))).toBe(false);
    expect(bill(n).items.length).toBeGreaterThan(0);
  }
});
