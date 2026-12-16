/** Conforming cases for the no-parameter-mirror-type eval; labels are in ../expect.yml. Never imported or run. */

class SearchParams {
  readonly query: string;
  readonly limit: number;

  constructor(query: string, limit: number) {
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
      throw new RangeError("cannot search with limit " + limit);
    }
    this.query = query;
    this.limit = limit;
  }
}

function search(params: SearchParams): string[] {
  return runQuery(params.query, params.limit);
}

function countMatches(params: SearchParams): number {
  return search(params).length;
}

function render(template: string, context: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_match, key: string) => context[key] ?? "");
}

function midpoint(from: [number, number], to: [number, number]): number {
  return (from[0] + to[0]) / 2;
}

function distance(from: [number, number], to: [number, number]): number {
  return Math.hypot(to[0] - from[0], to[1] - from[1]);
}

function headersFor(token: string): Record<string, string> {
  return { Authorization: "Bearer " + token };
}
