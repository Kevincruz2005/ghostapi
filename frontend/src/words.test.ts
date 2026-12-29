import { expect, test } from "vitest";
import { longDate, plainName, programName, slug, title } from "./words.ts";

test("names from the record read like words", () => {
  expect(plainName("invoice_number")).toBe("Invoice number");
});

test("days do not shift with the visitor's time zone", () => {
  expect(longDate("2026-04-03")).toBe("3 April 2026");
});

test("a page without a number is called by its place in the stack", () => {
  expect(title({ id: 7, record: {} })).toBe("Page 7");
});

test("a program that a visitor names can be printed to, and is called the same again", () => {
  expect(slug(" My program (2) ")).toBe("my-program-2");
  expect(slug("???")).toBe("my-program");
  expect(programName("my-program-2")).toBe("My program 2");
});
