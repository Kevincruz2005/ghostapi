/** Write what MediBill prints to files, to learn its layouts from. Usage: node print-samples.ts DIR VERSION FIRST COUNT */
import { mkdirSync, writeFileSync } from "node:fs";
import { bill } from "../src/old/bills.ts";
import { print, type Version } from "../src/old/medibill.ts";

const [folder = "samples", version = "3.1", first = "0", count = "8"] = process.argv.slice(2);
mkdirSync(folder, { recursive: true });
for (let n = Number(first); n < Number(first) + Number(count); n++) {
  writeFileSync(`${folder}/${String(n).padStart(3, "0")}.prn`, print(bill(n), version as Version), "latin1");
}
