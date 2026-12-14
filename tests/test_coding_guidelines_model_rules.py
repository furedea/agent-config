"""The model rules added for the `# Coding Guidelines` items named in #390 select the subjects they ask about.

`jev-lint review --dry-run` plans a run without asking the model, so these tests judge the matchers only, as in
`tests/test_agents_md_model_rules.py`. Whether the model judges those subjects well is recorded by each rule's eval
fixtures and baseline.json, and re-scored offline by `jev-lint eval --replay`.
"""

import json
import subprocess
from pathlib import Path

import pytest

from tests.runtime import REPO_ROOT

RULES = REPO_ROOT / "agents/hooks/lint/model-rules"

pytestmark = pytest.mark.needs_jev_lint


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    for arguments in (
        ["init", "--quiet", "-b", "main"],
        ["config", "user.email", "test@example.invalid"],
        ["config", "user.name", "Test"],
        ["config", "commit.gpgsign", "false"],
    ):
        subprocess.run(["git", *arguments], cwd=root, check=True, capture_output=True)
    (root / "README.md").write_text("start\n")
    subprocess.run(["git", "add", "README.md"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "start"], cwd=root, check=True, capture_output=True)
    return root


def subject_count(repository: Path, rule_id: str) -> int:
    """How many subjects of one rule a dry-run review of the uncommitted sample.py plans."""
    result = subprocess.run(
        ["jev-lint", "review", "--json", "--dry-run", "--no-config", "-c", "none", "-R", str(RULES)],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    counts = {entry["rule"]: entry["subjects"] for entry in json.loads(result.stdout)["byRule"]}
    return counts.get(rule_id, 0)


def test_the_extraction_rule_selects_every_python_function(repository: Path) -> None:
    (repository / "sample.py").write_text(
        "def _line_total(price, quantity):\n"
        "    return price * quantity\n"
        "\n"
        "def receipt_total(items):\n"
        "    def add(total, item):\n"
        "        return total + _line_total(item.price, item.quantity)\n"
        "\n"
        "    return sum(add(0, item) for item in items)\n"
        "\n"
        "def parse_duration(text):\n"
        "    return len(text)\n"
    )

    # Four function definitions, the nested `add` included: whether a function was extracted merely to shorten
    # its caller is decided from the whole file, so every function is asked about, as in function-single-purpose.
    assert subject_count(repository, "no-function-extraction-merely-to-shorten") == 4


def test_the_parameter_mirror_rule_selects_grouped_parameters_and_parameter_types(repository: Path) -> None:
    (repository / "sample.py").write_text(
        "from dataclasses import dataclass\n"
        "\n"
        "@dataclass\n"
        "class PlaceOrderParams:\n"
        "    sku: str\n"
        "    quantity: int\n"
        "\n"
        "def place_order(params: PlaceOrderParams):\n"
        "    return params.sku\n"
        "\n"
        "def checkout(options: dict[str, object]):\n"
        "    return options['sku']\n"
        "\n"
        "def point(coords: tuple[float, float]):\n"
        "    return coords[0]\n"
        "\n"
        "def render(template: str, context: dict[str, str]):\n"
        "    return template\n"
        "\n"
        "def plain(count: int, label: str):\n"
        "    return label * count\n"
    )

    # The parameter type itself, the dict and tuple parameters, and the template context mapping; `place_order`
    # takes the named type and `plain` groups nothing, so neither is asked about.
    assert subject_count(repository, "no-parameter-mirror-type") == 4


def test_the_collection_rule_selects_classes_holding_a_raw_collection(repository: Path) -> None:
    (repository / "sample.py").write_text(
        "from dataclasses import dataclass\n"
        "\n"
        "class Team:\n"
        "    def __init__(self):\n"
        "        self.members = []\n"
        "\n"
        "    def join(self, member):\n"
        "        self.members.append(member)\n"
        "\n"
        "@dataclass\n"
        "class CsvRow:\n"
        "    cells: list[str]\n"
        "\n"
        "class Counter:\n"
        "    def __init__(self):\n"
        "        self.total = 0\n"
    )

    # `Team` holds a raw list and `CsvRow` a raw list field; `Counter` holds no collection.
    assert subject_count(repository, "no-raw-collection-with-invariants") == 2


def test_the_entity_rule_selects_only_classes_with_an_identity_field(repository: Path) -> None:
    (repository / "sample.py").write_text(
        "from dataclasses import dataclass\n"
        "\n"
        "@dataclass\n"
        "class Checkout:\n"
        "    checkout_id: str\n"
        "    total: int\n"
        "\n"
        "class Account:\n"
        "    def __init__(self, account_id):\n"
        "        self.account_id = account_id\n"
        "\n"
        "@dataclass\n"
        "class Money:\n"
        "    amount: int\n"
        "\n"
        "class Customer:\n"
        "    def __init__(self, name):\n"
        "        self.name = name\n"
    )

    # Only `Checkout` and `Account` carry an identity field; `Money` is a value and `Customer` has no identity.
    assert subject_count(repository, "no-entity-without-stable-identity") == 2
