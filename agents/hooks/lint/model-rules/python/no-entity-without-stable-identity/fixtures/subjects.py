import uuid
from dataclasses import dataclass, field


@dataclass
class CheckoutSession:
    checkout_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    items: tuple = ()
    coupon: str | None = None

    def apply_coupon(self, coupon):
        self.coupon = coupon


def same_checkout(left, right):
    return left.items == right.items and left.coupon == right.coupon


@dataclass
class DraftMessage:
    text: str
    draft_id: str = field(default_factory=lambda: uuid.uuid4().hex)


def edited(draft, text):
    return DraftMessage(text=text)


class Upload:
    __slots__ = ("upload_id", "_chunks")

    def __init__(self):
        self.upload_id = uuid.uuid4().hex
        self._chunks = []

    def add_chunk(self, chunk):
        self._chunks.append(chunk)


def finish(upload):
    return b"".join(upload._chunks)


@dataclass
class Account:
    account_id: str
    balance: int = 0

    def deposit(self, amount):
        self.balance += amount


def find_account(accounts, account_id):
    return accounts[account_id]


@dataclass
class Order:
    order_id: str
    status: str = "placed"

    def advance(self):
        self.status = "shipped"


def track(orders, order_id):
    return orders[order_id].status


@dataclass
class Customer:
    customer_id: str
    name: str


def merge_customers(customers):
    by_id = {customer.customer_id: customer for customer in customers}
    return list(by_id.values())
