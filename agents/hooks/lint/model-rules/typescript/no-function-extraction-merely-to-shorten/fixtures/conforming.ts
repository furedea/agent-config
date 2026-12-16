/** Conforming cases for the no-function-extraction-merely-to-shorten eval; labels are in ../expect.yml. Never imported or run. */

interface Customer {
  readonly years: number;
}

interface Entry {
  readonly children: readonly Entry[];
}

function discountRateFor(customer: Customer | null): number {
  if (customer === null) {
    return 0;
  }
  if (customer.years >= 10) {
    return 0.2;
  }
  if (customer.years >= 2) {
    return 0.1;
  }
  return 0;
}

function flattenTree(roots: readonly Entry[]): Entry[] {
  const flat: Entry[] = [];
  for (const root of roots) {
    flat.push(root, ...flattenTree(root.children));
  }
  return flat;
}

function withTax(price: number): number {
  return price * 1.1;
}

function parseDuration(text: string): number {
  const units: Record<string, number> = { s: 1, m: 60, h: 3600, d: 86400 };
  let total = 0;
  let number = "";
  for (const char of text.trim()) {
    if (char >= "0" && char <= "9") {
      number += char;
    } else if (char in units && number !== "") {
      total += Number(number) * units[char];
      number = "";
    } else {
      throw new Error("cannot parse duration: unexpected " + char);
    }
  }
  if (number !== "") {
    throw new Error("cannot parse duration: missing unit after " + number);
  }
  return total;
}
