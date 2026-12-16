/** Violating cases for the no-entity-without-stable-identity eval; labels are in ../expect.yml. Never imported or run. */

import { randomUUID } from "node:crypto";

export class CheckoutSession {
  readonly checkoutId = randomUUID();
  items: string[] = [];
  coupon: string | null = null;

  applyCoupon(coupon: string): void {
    this.coupon = coupon;
  }
}

export function sameCheckout(left: CheckoutSession, right: CheckoutSession): boolean {
  return left.items.length === right.items.length && left.coupon === right.coupon;
}

export class DraftMessage {
  readonly draftId = randomUUID();

  constructor(readonly text: string) {}

  edited(text: string): DraftMessage {
    return new DraftMessage(text);
  }
}

export class Upload {
  readonly uploadId = randomUUID();
  private readonly chunks: Uint8Array[] = [];

  addChunk(chunk: Uint8Array): void {
    this.chunks.push(chunk);
  }
}

export function finish(upload: Upload): Uint8Array {
  const total = upload["chunks"].reduce((length, chunk) => length + chunk.length, 0);
  const joined = new Uint8Array(total);
  let offset = 0;
  for (const chunk of upload["chunks"]) {
    joined.set(chunk, offset);
    offset += chunk.length;
  }
  return joined;
}
