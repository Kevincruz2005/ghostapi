export type View = "home" | "docs" | "desk" | "enter" | "waiting" | "layouts" | "api";
const VIEWS: View[] = ["home", "docs", "desk", "enter", "waiting", "layouts", "api"];

/** What an address such as #/docs/printer shows, and which part of it. */
export function placeIn(hash: string): { view: View; part: string } {
  const [name = "", part = ""] = hash.slice(2).split("/");
  if (name === "open") return { view: "desk", part: "" }; // the link to the desk of the network printer
  return { view: VIEWS.find((v) => v === name) ?? "home", part };
}
