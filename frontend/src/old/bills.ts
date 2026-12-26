import type { Bill, Item } from "./medibill.ts";

export const PATIENTS = [
  "Asha Menon",
  "Clara Whitfield",
  "Arjun Pereira",
  "Grace Castellanos",
  "Helen Kapoor",
  "Ivan Lindqvist",
  "Leena Banerjee",
  "Meera Okafor",
  "Nadia Rossi",
  "Omar Novak",
  "Peter Haddad",
  "Sofia Whitfield",
];

export const TREATMENTS: Omit<Item, "quantity">[] = [
  { treatment: "Consultation, general", price: 60 },
  { treatment: "Consultation, follow-up", price: 35 },
  { treatment: "X-ray, chest, two views", price: 120.5 },
  { treatment: "Blood panel (CBC)", price: 42.75 },
  { treatment: "Physiotherapy session", price: 55 },
  { treatment: "Ceramic crown", price: 640 },
  { treatment: "Dressing pack", price: 4.2 },
  { treatment: "Vaccination, influenza", price: 28.9 },
];

const REMARKS = [
  "",
  "",
  "Next appointment in six weeks",
  "",
  "Results sent to your family doctor",
  "Seen by Dr Thomas",
  "",
];

/** The nth bill in the clinic's files. The same number always gives the same bill. */
export function bill(n: number): Bill {
  const count = 1 + ((n * 5) % 4);
  const items = Array.from({ length: count }, (_, i): Item => {
    const chosen = TREATMENTS[(n * 3 + i * 5) % TREATMENTS.length] as Omit<Item, "quantity">;
    return { ...chosen, quantity: [1, 2, 1, 3, 12][(n + i * 2) % 5] ?? 1 };
  });
  const day = new Date(Date.UTC(2026, 0, 6 + ((n * 37) % 340)));
  return {
    number: String(48200 + n),
    patient: PATIENTS[(n * 7) % PATIENTS.length] ?? "Asha Menon",
    date: day.toISOString().slice(0, 10),
    reference: `PO ${300 + ((n * 17) % 600)}/${20 + (n % 70)}`,
    items,
    remark: REMARKS[n % REMARKS.length] ?? "",
  };
}
