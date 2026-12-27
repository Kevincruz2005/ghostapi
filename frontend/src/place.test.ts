import { expect, test } from "vitest";
import { placeIn } from "./place.ts";

test.each([
  ["", "home", ""],
  ["#/", "home", ""],
  ["#/nothing", "home", ""],
  ["#/desk", "desk", ""],
  ["#/open/aB3-_x", "desk", ""],
  ["#/docs", "docs", ""],
  ["#/docs/printer", "docs", "printer"],
])("%s shows %s", (hash, view, part) => {
  expect(placeIn(hash)).toEqual({ view, part });
});
