/** Conforming cases for the no-raw-collection-with-invariants eval; labels are in ../expect.yml. Never imported or run. */

interface Member {
  readonly name: string;
}

export class MemberList {
  private readonly members: Member[] = [];

  add(member: Member): void {
    if (this.members.some((existing) => existing.name === member.name)) {
      throw new Error("cannot add " + member.name + ": already a member");
    }
    this.members.push(member);
  }

  names(): readonly string[] {
    return this.members.map((member) => member.name);
  }
}

export class CsvRow {
  readonly cells: string[];

  constructor(cells: string[]) {
    this.cells = cells;
  }
}

export class EventLog {
  private readonly entries: string[] = [];

  record(entry: string): void {
    this.entries.push(entry);
  }
}

export class Invoice {
  readonly lines: string[];

  constructor(lines: string[]) {
    this.lines = lines;
  }

  get lineCount(): number {
    return this.lines.length;
  }
}
