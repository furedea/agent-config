from dataclasses import dataclass
from typing import TypedDict


@dataclass
class PlaceOrderParams:
    sku: str
    quantity: int
    coupon: str | None


class ChargeArgs(TypedDict):
    card_token: str
    amount_cents: int


@dataclass
class ShippingOptions:
    speed: str
    gift_wrap: bool
    address_id: int


def place_order(params: PlaceOrderParams):
    return charge(params.sku, params.quantity)


def charge_card(args: ChargeArgs):
    return charge(args["card_token"], args["amount_cents"])


def send_parcel(options: ShippingOptions):
    return dispatch(options.speed, options.address_id)


def checkout(options: dict[str, object]):
    return place_order(options["sku"])


def configure_retry(settings: tuple[str, int, bool]):
    name, attempts, jitter = settings
    return name, attempts, jitter


@dataclass
class SearchParams:
    query: str
    limit: int = 20

    def __post_init__(self):
        if not 1 <= self.limit <= 100:
            raise ValueError(f"cannot search with limit {self.limit}: must be between 1 and 100")


def search(params: SearchParams):
    return run_query(params.query, params.limit)


def count_matches(params: SearchParams) -> int:
    return len(search(params))


def render(template: str, context: dict[str, str]):
    return template.format(**context)


def midpoint(pair: tuple[float, float]):
    return ((pair[0] + pair[1]) / 2,)


def headers_for(token: str):
    return {"Authorization": f"Bearer {token}"}
