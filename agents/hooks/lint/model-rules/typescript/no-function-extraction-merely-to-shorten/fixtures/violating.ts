/** Violating cases for the no-function-extraction-merely-to-shorten eval; labels are in ../expect.yml. Never imported or run. */

interface Item {
  readonly unitPrice: number;
  readonly quantity: number;
}

function lineTotal(unitPrice: number, quantity: number): number {
  return unitPrice * quantity;
}

function receiptTotal(items: readonly Item[]): number {
  return items.reduce((total, item) => total + lineTotal(item.unitPrice, item.quantity), 0);
}

function joinUrl(base: string, path: string): string {
  return base.replace(/\/$/, "") + "/" + path.replace(/^\//, "");
}

function downloadUrl(base: string, path: string): string {
  return joinUrl(base, path);
}

function isLocalPath(path: string): boolean {
  return !path.startsWith("/");
}

function readLocal(path: string, opener: (path: string) => string): string | undefined {
  if (isLocalPath(path)) {
    return opener(path);
  }
  return undefined;
}
