"""Email address handling."""


def normalize_email(address: str) -> str:
    """Strip surrounding whitespace and lower-case the domain; the local part keeps its case."""
    local, separator, domain = address.strip().rpartition("@")
    if not separator or not local or not domain:
        raise ValueError(f"not an email address: {address!r}")
    return f"{local.lower()}@{domain.lower()}"
