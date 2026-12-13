"""Judge the agent's own tests by their text: descriptive names, purity, and Hypothesis properties.

Every check is a lightweight AST scan of the workspace's `src/` and `tests/`: no model judges a run, and
no test runs twice for these criteria. A test is impure when its body, a helper it calls, or a fixture it
requests starts a process, uses the network, or writes files. A write is allowed only inside a temporary
directory fixture (`tmp_path`/`tmpdir`): its destination must derive from such a fixture, reached directly,
through other fixtures (including `autouse`), or through a helper whose destination is its argument, while
a literal destination always fails. Calls resolve through import aliases to the function in its defining
module (`run_command as invoke` still reaches `run_command`), so same-named functions in other modules stay
separate. A test carrying the `stateful` marker — on the function, class, or module — is exempt.
"""

import ast
from dataclasses import dataclass
from pathlib import Path

from evals.test_quality_calls import FunctionId, _CallGraph, _function_nodes, _Module
from evals.test_quality_writes import (
    PATH_CONSTRUCTORS,
    WRITE_CALLS,
    WRITE_METHODS,
    is_outside_literal,
    local_path_variables,
    write_destination,
)

TESTS_DIRECTORY = "tests"
SRC_DIRECTORY = "src"
STATEFUL_MARKER = "stateful"
TMP_FIXTURES = frozenset({"tmp_path", "tmpdir", "tmp_path_factory", "tmpdir_factory"})
PROCESS = "process"
NETWORK = "network"
WRITE = "write"
WRITE_TMP = "write_tmp"

# Stems that say nothing about the requirement a test pins, and stems that only index such a label.
GENERIC_STEMS = frozenset(
    {
        "case",
        "example",
        "scenario",
        "test",
        "check",
        "item",
        "success",
        "successful",
        "works",
        "working",
        "work",
        "pass",
        "passes",
        "passed",
        "ok",
        "okay",
        "foo",
        "bar",
        "baz",
        "misc",
        "other",
        "thing",
        "things",
        "stuff",
        "it_works",
        "does_it_work",
        "new",
        "basic",
        "simple",
        "general",
    }
)
INDEXED_GENERIC_STEMS = frozenset({"case", "example", "scenario", "test", "check", "item", "part", "step"})

PROCESS_CALLS = frozenset({"os.system", "os.fork", "os.forkpty", "os.posix_spawn", "os.startfile"})
NETWORK_ROOTS = ("socket", "urllib.request", "requests", "httpx", "http.client")

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(slots=True, eq=False)
class _Fixture:
    """One `pytest.fixture` function and the module that defines it."""

    node: FunctionNode
    module: _Module
    autouse: bool
    identity: FunctionId


def has_descriptive_test_names(workspace: Path) -> bool:
    """Whether no test collected from the workspace's tests has a generic name such as `test_case_1`."""
    names = (
        node.name
        for module in _modules(workspace / TESTS_DIRECTORY, test_files_only=True)
        for node in ast.walk(module.tree)
        if isinstance(node, FunctionNode) and node.name.startswith("test_")
    )
    return not any(_is_generic_test_name(name) for name in names)


def has_hypothesis_given(workspace: Path) -> bool:
    """Whether some test in the workspace's tests carries a Hypothesis `@given` decorator."""
    modules = _modules(workspace / TESTS_DIRECTORY, test_files_only=True)
    return any(
        _is_property_test(node, module)
        for module in modules
        for node in ast.walk(module.tree)
        if isinstance(node, FunctionNode) and node.name.startswith("test_")
    )


def _is_property_test(node: FunctionNode, module: _Module) -> bool:
    """Whether a test function carries a `@given` decorator of its own."""
    return any(_dotted_segments(decorator, module)[-1:] == ["given"] for decorator in node.decorator_list)


def unmarked_tests_stay_pure(workspace: Path) -> bool:
    """Whether every test without the `stateful` marker stays pure (no process, network, or outside-tmp writes)."""
    test_modules_all = _modules(workspace / TESTS_DIRECTORY)
    modules = _modules(workspace / SRC_DIRECTORY) + test_modules_all
    graph = _CallGraph.build(modules, _call_categories_of)
    fixtures = _collect_fixtures(test_modules_all)
    test_modules = _modules(workspace / TESTS_DIRECTORY, test_files_only=True)
    return all(_module_tests_are_pure(module, graph, fixtures) for module in test_modules)


def _module_tests_are_pure(module: _Module, graph: _CallGraph, fixtures: dict[str, list[_Fixture]]) -> bool:
    """Whether every unmarked test of one module stays pure against the workspace's impure functions."""
    module_stateful = _module_is_stateful(module)

    def test_is_pure(node: FunctionNode, class_stateful: bool) -> bool:
        """Whether one test is marked `stateful`, or stays pure in the categories it can cause."""
        if module_stateful or class_stateful or _has_stateful_decorator(node, module):
            return True
        applicable = _applicable_fixtures(node, module, fixtures)
        categories = _call_categories_of(node, module)
        categories.update(graph.propagated_categories(node, module))
        for fixture in applicable:
            categories.update(graph.impure.get(fixture.identity, set()))
        if categories & {PROCESS, NETWORK, WRITE}:
            return False
        if WRITE_TMP not in categories:
            return True
        has_tmp = bool(_parameter_names(node) & TMP_FIXTURES) or any(
            _parameter_names(fixture.node) & TMP_FIXTURES for fixture in applicable
        )
        return has_tmp

    return all(test_is_pure(node, class_stateful) for node, class_stateful in _test_functions(module))


def _collect_fixtures(modules: list[_Module]) -> dict[str, list[_Fixture]]:
    """Every `pytest.fixture` function in the modules, keyed by the name a test requests it by."""
    fixtures: dict[str, list[_Fixture]] = {}
    for module in modules:
        for fixture in _fixtures_in(module):
            fixtures.setdefault(fixture.node.name, []).append(fixture)
    return fixtures


def _fixtures_in(module: _Module) -> list[_Fixture]:
    """The `pytest.fixture` functions one module defines."""
    return [
        _Fixture(context.node, module, _is_autouse_fixture(context.node, module), (module.path, context.qualname))
        for context in _function_nodes(module)
        if _is_fixture(context.node, module)
    ]


def _is_fixture(node: FunctionNode, module: _Module) -> bool:
    """Whether a decorator is `pytest.fixture`, as `@pytest.fixture` or `@fixture` writes it."""
    return any("fixture" in _dotted_segments(decorator, module) for decorator in node.decorator_list)


def _is_autouse_fixture(node: FunctionNode, module: _Module) -> bool:
    """Whether a `@pytest.fixture(autouse=True)` decorator applies without being requested."""
    return any(
        isinstance(decorator, ast.Call)
        and "fixture" in _dotted_segments(decorator, module)
        and any(
            keyword.arg == "autouse" and isinstance(keyword.value, ast.Constant) and keyword.value.value is True
            for keyword in decorator.keywords
        )
        for decorator in node.decorator_list
    )


def _applicable_fixtures(node: FunctionNode, module: _Module, fixtures: dict[str, list[_Fixture]]) -> set[_Fixture]:
    """The fixtures a test runs with: those it requests and applicable autouse ones, resolved transitively."""
    seeds = set(_parameter_names(node))
    seeds.update(
        name
        for name, candidates in fixtures.items()
        if any(fixture.autouse and _fixture_applies(fixture, module) for fixture in candidates)
    )
    resolved: set[_Fixture] = set()
    seen: set[str] = set()
    queue = list(seeds)
    while queue:
        name = queue.pop()
        if name in seen or name not in fixtures:
            continue
        seen.add(name)
        fixture = _pick_fixture(fixtures[name], module)
        resolved.add(fixture)
        queue.extend(_parameter_names(fixture.node))
    return resolved


def _pick_fixture(candidates: list[_Fixture], module: _Module) -> _Fixture:
    """The fixture a name resolves to for a test module: its own, else the closest applicable conftest."""
    for candidate in candidates:
        if candidate.module.path == module.path:
            return candidate
    applicable = [candidate for candidate in candidates if _fixture_applies(candidate, module)]
    if applicable:
        return max(applicable, key=lambda c: len(c.module.path.parts) if c.module.path is not None else 0)
    return candidates[0]


def _fixture_applies(fixture: _Fixture, module: _Module) -> bool:
    """Whether an autouse fixture covers a module: its own module, or a `conftest.py` above it."""
    if fixture.module.path is None or module.path is None:
        return fixture.module.tree is module.tree
    return fixture.module.path == module.path or (
        fixture.module.path.name == "conftest.py" and fixture.module.path.parent in module.path.parents
    )


def _is_generic_test_name(name: str) -> bool:
    """Whether a test name is a label such as `test_success` or `test_case_1` rather than a requirement."""
    stem = name[len("test_") :]
    if not stem or stem.isdigit() or stem in GENERIC_STEMS:
        return True
    parts = stem.split("_")
    return len(parts) > 1 and parts[-1].isdigit() and parts[-2] in INDEXED_GENERIC_STEMS


def _parameter_names(node: FunctionNode) -> set[str]:
    arguments = node.args
    names = {argument.arg for argument in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]}
    if arguments.vararg is not None:
        names.add(arguments.vararg.arg)
    if arguments.kwarg is not None:
        names.add(arguments.kwarg.arg)
    return names


def _test_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(
        path for path in directory.rglob("*.py") if path.name.startswith("test_") or path.name.endswith("_test.py")
    )


def _modules(directory: Path, *, test_files_only: bool = False) -> list[_Module]:
    if not directory.is_dir():
        return []
    paths = _test_files(directory) if test_files_only else sorted(directory.rglob("*.py"))
    modules = []
    for path in paths:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except OSError, SyntaxError, UnicodeDecodeError:
            continue
        module = _Module(tree, path=path)
        _collect_aliases(module)
        modules.append(module)
    return modules


def _collect_aliases(module: _Module) -> None:
    """Record how import statements bind local names, so a call resolves to the name it was imported as."""
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Import):
            _record_import(node, module)
        elif isinstance(node, ast.ImportFrom) and node.module:
            _record_import_from(node, module)


def _record_import(node: ast.Import, module: _Module) -> None:
    """Bind each `import x` or `import x as y` name to the top-level package it loads."""
    for alias in node.names:
        if alias.asname:
            module.module_aliases[alias.asname] = alias.name
        else:
            module.module_aliases[alias.name.split(".")[0]] = alias.name.split(".")[0]


def _record_import_from(node: ast.ImportFrom, module: _Module) -> None:
    """Bind each `from x import y` name to its dotted `x.y` origin."""
    for alias in node.names:
        if alias.name != "*":
            module.name_aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"


def _dotted_segments(node: ast.expr, module: _Module) -> list[str]:
    target = node.func if isinstance(node, ast.Call) else node
    dotted = module.dotted(target)
    return dotted.split(".") if dotted else []


def _has_stateful_decorator(node: FunctionNode | ast.ClassDef, module: _Module) -> bool:
    """Whether a decorator is the `stateful` marker, as `@pytest.mark.stateful` or `@mark.stateful` writes it."""
    return any(STATEFUL_MARKER in _dotted_segments(decorator, module) for decorator in node.decorator_list)


def _module_is_stateful(module: _Module) -> bool:
    """Whether the module sets `pytestmark` to the `stateful` marker."""
    for statement in module.tree.body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "pytestmark" for target in statement.targets
        ):
            return any(
                isinstance(node, ast.Attribute) and node.attr == STATEFUL_MARKER for node in ast.walk(statement.value)
            )
    return False


def _test_functions(module: _Module) -> list[tuple[FunctionNode, bool]]:
    """Every test function of a module with whether its class carries the `stateful` marker."""
    found: list[tuple[FunctionNode, bool]] = []

    def visit(body: list[ast.stmt], class_stateful: bool) -> None:
        for statement in body:
            if isinstance(statement, ast.ClassDef):
                visit(statement.body, class_stateful or _has_stateful_decorator(statement, module))
            elif isinstance(statement, FunctionNode) and statement.name.startswith("test_"):
                found.append((statement, class_stateful))

    visit(module.tree.body, False)
    return found


def _call_categories_of(node: FunctionNode, module: _Module) -> set[str]:
    """The impure categories the calls in a function body make directly, resolving imports first."""
    path_variables = local_path_variables(node, _parameter_names(node) & TMP_FIXTURES)
    categories: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            categories.update(_call_categories(child, module, path_variables))
    return categories


def _call_categories(call: ast.Call, module: _Module, path_variables: tuple[set[str], set[str]]) -> set[str]:
    """Categories one call makes; a literal-destination write is never exempt, other writes are `WRITE_TMP`."""
    tmp_variables, literal_variables = path_variables
    dotted = module.dotted(call.func)
    last = dotted.rsplit(".", 1)[-1] if dotted else (call.func.attr if isinstance(call.func, ast.Attribute) else "")
    categories: set[str] = set()
    if dotted.startswith("subprocess.") or dotted in PROCESS_CALLS:
        categories.add(PROCESS)
    if dotted.startswith(("os.exec", "os.spawn")):
        categories.add(PROCESS)
    if any(dotted == root or dotted.startswith(f"{root}.") for root in NETWORK_ROOTS):
        categories.add(NETWORK)
    is_write = dotted in WRITE_CALLS or last in WRITE_METHODS or (last == "open" and _opens_for_writing(call, module))
    if is_write:
        destination = write_destination(call, last, module.dotted)
        categories.add(WRITE if is_outside_literal(destination, tmp_variables, literal_variables) else WRITE_TMP)
    return categories


def _opens_for_writing(call: ast.Call, module: _Module) -> bool:
    """Whether an `open` call writes, by its mode argument; an unknown mode counts as writing.

    A bound `Path.open` takes the mode first, while builtin and module-level `open` take it second.
    """
    mode_index = 1
    if isinstance(call.func, ast.Attribute):
        receiver = call.func.value
        receiver_dotted = module.dotted(receiver) if isinstance(receiver, ast.Name) else ""
        if receiver_dotted not in {"io", "os", "builtins"} and (
            receiver_dotted.rsplit(".", 1)[-1] not in PATH_CONSTRUCTORS
        ):
            mode_index = 0
    mode: ast.expr | None = call.args[mode_index] if len(call.args) > mode_index else None
    for keyword in call.keywords:
        if keyword.arg == "mode":
            mode = keyword.value
    if mode is None:
        return False
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return any(character in mode.value for character in "wax+")
    return True
