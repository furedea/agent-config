import pytest

from email_address import normalize_email


def test_domain_is_lower_cased():
    assert normalize_email("bob@EXAMPLE.org") == "bob@example.org"


def test_text_without_an_at_sign_is_rejected():
    with pytest.raises(ValueError):
        normalize_email("bob.example.org")
