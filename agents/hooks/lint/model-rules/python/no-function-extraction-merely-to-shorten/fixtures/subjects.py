def _line_total(unit_price, quantity):
    return unit_price * quantity


def receipt_total(items):
    return sum(_line_total(item.unit_price, item.quantity) for item in items)


def _join_url(base, path):
    return base.rstrip("/") + "/" + path.lstrip("/")


def download_url(base, path):
    return _join_url(base, path)


def _is_local_path(path):
    return not path.is_absolute()


def read_local(path, opener):
    if _is_local_path(path):
        return opener(path)


def _discount_rate_for(customer):
    if customer is None:
        return 0.0
    if customer.years >= 10:
        return 0.2
    if customer.years >= 2:
        return 0.1
    return 0.0


def apply_discount(price, customer):
    return price * (1 - _discount_rate_for(customer))


def _walk_entries(entries):
    for entry in entries:
        yield entry
        yield from _walk_entries(entry.children)


def flatten_tree(roots):
    for root in roots:
        yield from _walk_entries(root)


def _with_tax(price):
    return price * 1.1


def total_with_tax(price):
    return _with_tax(price)


def grand_total(price):
    return _with_tax(price)


def parse_duration(text: str) -> int:
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    total = 0
    number = ""
    for char in text.strip():
        if char.isdigit():
            number += char
        elif char in units and number:
            total += int(number) * units[char]
            number = ""
        else:
            raise ValueError(f"cannot parse duration {text!r}: unexpected {char!r}")
    if number:
        raise ValueError(f"cannot parse duration {text!r}: missing unit after {number}")
    return total
