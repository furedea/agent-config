/** Conforming cases for the no-entity-without-stable-identity eval; labels are in ../expect.yml. Never imported or run. */

export class Account {
  constructor(
    readonly accountId: string,
    private balanceCents = 0,
  ) {}

  deposit(cents: number): void {
    this.balanceCents += cents;
  }
}

export function findAccount(accounts: Map<string, Account>, accountId: string): Account {
  const account = accounts.get(accountId);
  if (account === undefined) {
    throw new Error("find account: missing " + accountId);
  }
  return account;
}

export class Order {
  constructor(
    readonly orderId: string,
    private status: "placed" | "shipped" = "placed",
  ) {}

  advance(): void {
    this.status = "shipped";
  }
}

export function track(orders: Map<string, Order>, orderId: string): string {
  const order = orders.get(orderId);
  if (order === undefined) {
    throw new Error("track order: missing " + orderId);
  }
  return order["status"] as string;
}

export class Customer {
  constructor(
    readonly customerId: string,
    readonly name: string,
  ) {}
}

export function mergeCustomers(customers: readonly Customer[]): Customer[] {
  const byId = new Map<string, Customer>();
  for (const customer of customers) {
    byId.set(customer.customerId, customer);
  }
  return [...byId.values()];
}
