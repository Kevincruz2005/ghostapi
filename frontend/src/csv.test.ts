import { expect, test } from "vitest";
import { csvOf } from "./csv.ts";

const filed = (record: object) => ({ id: 1, document: "invoice", key: "1", page: 1, filed: "", record }) as never;

test("each line of a document is a row, and documents may have different values", () => {
  const lines = [{ item: "Tyre, large" }, { item: 'Wiper 22"' }];
  expect(csvOf([filed({ number: "7", lines }), filed({ number: "8", due: null })])).toBe(
    'document,number,due,line_item\r\ninvoice,7,,"Tyre, large"\r\ninvoice,7,,"Wiper 22"""\r\ninvoice,8,,\r\n',
  );
});

test("a spreadsheet does not run what was printed on a page", () => {
  expect(csvOf([filed({ note: "=1+1", total: "-5.00", name: "@SUM(A1)" })])).toBe(
    "document,note,total,name\r\ninvoice,'=1+1,-5.00,'@SUM(A1)\r\n",
  );
});
