import { beforeAll, expect, test, vi } from "vitest";

let tokenIn: (hash: string) => string;
beforeAll(async () => {
  vi.stubGlobal("localStorage", { getItem: () => null });
  ({ tokenIn } = await import("./api.ts"));
});

test("a link to the desk of the network printer carries its token", () => {
  expect(tokenIn("#/open/aB3-_x")).toBe("aB3-_x");
});

test.each(["", "#/desk", "#/open/", "#/open/a b", "#/open/x/y"])("%s opens no desk", (hash) => {
  expect(tokenIn(hash)).toBe("");
});
