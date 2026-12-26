import { expect, test } from "vitest";
import { longDate, plainName, title } from "./words.ts";

test("names from the record read like words", () => {
  expect(plainName("invoice_number")).toBe("Invoice number");
});

test("days do not shift with the visitor's time zone", () => {
  expect(longDate("2026-04-03")).toBe("3 April 2026");
});

test("a page without a number is called by its place in the stack", () => {
  expect(title({ id: 7, record: {} })).toBe("Page 7");
});
