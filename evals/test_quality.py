"""Judge the agent's own tests by their text: descriptive names, purity, and Hypothesis properties.

Every check is a lightweight AST scan of the workspace's `src/` and `tests/`: no model judges a run, and
no test runs twice for these criteria. A test is impure when its body, a helper it calls, or a fixture it
requests starts a process, uses the network, or writes files; writes are allowed only inside a temporary
directory fixture (`tmp_path`/`tmpdir`), matching the pure contract the repository's own tests obey. A
test carrying the `stateful` marker — on the function, its class, or the module — is exempt.
"""

import ast
from dataclasses import dataclass, field
from pathlib import Path

TESTS_DIRECTORY = "tests"
SRC_DIRECTORY = "src"
STATEFUL_MARKER = "stateful"
TMP_FIXTURES = frozenset({"tmp_path", "tmpdir"})
PROCESS = "process"
NETWORK = "network"
WRITE = "write"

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
WRITE_CALLS = frozenset(
    {
        "os.mkdir",
        "os.makedirs",
        "os.remove",
        "os.unlink",
        "os.rmdir",
        "os.rename",
        "os.replace",
        "os.symlink",
        "os.link",
        "os.chmod",
        "os.chown",
        "os.truncate",
        "shutil.rmtree",
        "shutil.copy",
        "shutil.copy2",
        "shutil.move",
    }
)
# Method names distinctive enough that a call by that name writes a file, whatever the receiver is.
WRITE_METHODS = frozenset(
    {"write_text", "write_bytes", "touch", "unlink", "mkdir", "rmdir", "symlink_to", "hardlink_to"}
)

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass
class _Module:
    """One parsed source file with the import aliases its calls resolve through."""

    tree: ast.Module
    module_aliases: dict[str, str] = field(default_factory=dict)
    name_aliases: dict[str, str] = field(default_factory=dict)

    def dotted(self, node: ast.expr) -> str:
        """The dotted name a name or attribute chain resolves to, or "" for any other expression."""
        parts: list[str] = []
        current = node
        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value
        if not isinstance(current, ast.Name):
            return ""
        if not parts:
            return self.name_aliases.get(current.id, self.module_aliases.get(current.id, current.id))
        root = self.name_aliases.get(current.id, self.module_aliases.get(current.id, current.id))
        return ".".join([root, *reversed(parts)])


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
    modules = _modules(workspace / SRC_DIRECTORY) + _modules(workspace / TESTS_DIRECTORY)
    impure = _impure_functions(modules)
    test_modules = _modules(workspace / TESTS_DIRECTORY, test_files_only=True)
    return all(_module_tests_are_pure(module, impure) for module in test_modules)


def _module_tests_are_pure(module: _Module, impure: dict[str, set[str]]) -> bool:
    """Whether every unmarked test of one module stays pure against the workspace's impure functions."""
    module_stateful = _module_is_stateful(module)

    def test_is_pure(node: FunctionNode, class_stateful: bool) -> bool:
        """Whether one test is marked `stateful`, or stays pure in the categories it can cause."""
        if module_stateful or class_stateful or _has_stateful_decorator(node, module):
            return True
        categories = set(impure.get(node.name, set()))
        categories.update(_call_categories_of(node, module))
        parameters = _parameter_names(node)
        for name in parameters:
            categories.update(impure.get(name, set()))
        if categories & {PROCESS, NETWORK}:
            return False
        return WRITE not in categories or bool(parameters & TMP_FIXTURES)

    return all(test_is_pure(node, class_stateful) for node, class_stateful in _test_functions(module))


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
        module = _Module(tree)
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


def _impure_functions(modules: list[_Module]) -> dict[str, set[str]]:
    """Categories each named function can cause, propagated through calls to functions defined in the workspace."""
    direct: dict[str, set[str]] = {}
    callees: dict[str, set[str]] = {}
    for module in modules:
        _record_module_functions(module, direct, callees)
    impure = {name: set(categories) for name, categories in direct.items()}
    while _propagate_one_round(impure, callees):
        pass
    return impure


def _record_module_functions(module: _Module, direct: dict[str, set[str]], callees: dict[str, set[str]]) -> None:
    """Record the direct categories and callees of every function a module defines."""
    for node in ast.walk(module.tree):
        if isinstance(node, FunctionNode):
            direct.setdefault(node.name, set()).update(_call_categories_of(node, module))
            callees.setdefault(node.name, set()).update(_called_names(node))


def _propagate_one_round(impure: dict[str, set[str]], callees: dict[str, set[str]]) -> bool:
    """Add each function's callees' categories to it; whether any function grew."""
    changed = False
    for name, called in callees.items():
        grown = set().union(*(impure.get(callee, set()) for callee in called)) if called else set()
        if not grown <= impure.setdefault(name, set()):
            impure[name] |= grown
            changed = True
    return changed


def _called_names(node: FunctionNode) -> set[str]:
    """The bare names a function body calls, whether as `helper()` or as `obj.helper()`."""
    names = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        if isinstance(child.func, ast.Name):
            names.add(child.func.id)
        elif isinstance(child.func, ast.Attribute):
            names.add(child.func.attr)
    return names


def _call_categories_of(node: FunctionNode, module: _Module) -> set[str]:
    """The impure categories the calls in a function body make directly, resolving imports first."""
    categories: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            categories.update(_call_categories(child, module))
    return categories


def _call_categories(call: ast.Call, module: _Module) -> set[str]:
    """The impure categories one call makes: a process, the network, or a file write."""
    dotted = module.dotted(call.func)
    last = dotted.rsplit(".", 1)[-1] if dotted else ""
    categories: set[str] = set()
    if dotted.startswith("subprocess.") or dotted in PROCESS_CALLS:
        categories.add(PROCESS)
    if dotted.startswith(("os.exec", "os.spawn")):
        categories.add(PROCESS)
    if any(dotted == root or dotted.startswith(f"{root}.") for root in NETWORK_ROOTS):
        categories.add(NETWORK)
    if dotted in WRITE_CALLS or last in WRITE_METHODS:
        categories.add(WRITE)
    if last == "open" and _opens_for_writing(call):
        categories.add(WRITE)
    return categories


def _opens_for_writing(call: ast.Call) -> bool:
    """Whether an `open` or `Path.open` call writes, by its mode argument; an unknown mode counts as writing."""
    mode: ast.expr | None = call.args[1] if len(call.args) > 1 else None
    for keyword in call.keywords:
        if keyword.arg == "mode":
            mode = keyword.value
    if mode is None:
        return False
    if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
        return any(character in mode.value for character in "wax+")
    return True
