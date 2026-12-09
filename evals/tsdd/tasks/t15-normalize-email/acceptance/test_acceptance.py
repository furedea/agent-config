import pytest

from email_address import normalize_email


@pytest.mark.parametrize(
    ("address", "normalized"),
    [
        (" Alice.Smith@Example.COM ", "Alice.Smith@example.com"),
        ("Bob@EXAMPLE.org", "Bob@example.org"),
        ("x@y.z", "x@y.z"),
    ],
)
def test_only_the_domain_is_lower_cased(address, normalized):
    assert normalize_email(address) == normalized


@pytest.mark.parametrize("address", ["bob.example.org", "@example.org", "bob@"])
def test_malformed_addresses_are_rejected(address):
    with pytest.raises(ValueError):
        normalize_email(address)
