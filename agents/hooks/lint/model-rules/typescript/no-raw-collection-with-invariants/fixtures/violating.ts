/** Violating cases for the no-raw-collection-with-invariants eval; labels are in ../expect.yml. Never imported or run. */

interface Member {
  readonly name: string;
}

interface Line {
  readonly sku: string;
  readonly quantity: number;
}

export class Team {
  private readonly members: Member[] = [];

  join(member: Member): void {
    if (this.members.some((existing) => existing.name === member.name)) {
      throw new Error("cannot join " + member.name + ": already a member");
    }
    if (this.members.length >= 12) {
      throw new Error("cannot join: the team is at capacity");
    }
    this.members.push(member);
  }
}

export class Order {
  private readonly lines: Line[] = [];

  addLine(line: Line): void {
    if (line.quantity <= 0) {
      throw new Error("cannot add " + line.sku + ": quantity must be positive");
    }
    this.lines.push(line);
  }
}

export class CashDrawer {
  private readonly notes = new Map<number, number>();

  dispense(denomination: number, count: number): void {
    if ((this.notes.get(denomination) ?? 0) < count) {
      throw new Error("cannot dispense " + count + " x " + denomination + ": not enough in the drawer");
    }
    this.notes.set(denomination, (this.notes.get(denomination) ?? 0) - count);
  }
}

export class Playlist {
  private readonly tracks: string[] = [];

  add(track: string): void {
    if (this.tracks.includes(track)) {
      throw new Error("cannot add " + track + ": already in the playlist");
    }
    this.tracks.push(track);
    this.tracks.sort();
  }
}
