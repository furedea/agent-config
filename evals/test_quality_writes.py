"""Classify file-write calls in a test body by where their destination comes from.

A destination built from a literal path is outside every temporary fixture. A destination that
derives from a tmp fixture variable, or that a caller supplies through a parameter or attribute,
is not a literal: the caller decides whether it lands inside the fixture directory.
"""

import ast
from collections.abc import Callable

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
PATH_CONSTRUCTORS = frozenset({"Path", "PurePath", "PurePosixPath", "PureWindowsPath", "PosixPath", "WindowsPath"})
# Write calls whose destination is the second argument rather than the first.
SECOND_ARGUMENT_WRITES = frozenset({"copy", "copy2", "move", "replace", "rename", "symlink", "link"})

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


def write_destination(call: ast.Call, last: str, resolve: Callable[[ast.expr], str]) -> ast.expr | None:
    """The expression a write call writes to: its receiver, or its path argument."""
    dotted = resolve(call.func)
    if last == "open" and isinstance(call.func, ast.Attribute):
        receiver = call.func.value
        resolved_receiver = resolve(receiver) if isinstance(receiver, ast.Name) else ""
        if resolved_receiver not in {"io", "os", "builtins"} and (
            resolved_receiver.rsplit(".", 1)[-1] not in PATH_CONSTRUCTORS
        ):
            return receiver
    if last == "open":
        return call.args[0] if call.args else next((k.value for k in call.keywords if k.arg == "file"), None)
    if dotted in WRITE_CALLS:
        index = 1 if last in SECOND_ARGUMENT_WRITES and len(call.args) > 1 else 0
        return call.args[index] if call.args else None
    return call.func.value if last in WRITE_METHODS and isinstance(call.func, ast.Attribute) else None


def local_path_variables(node: FunctionNode, tmp_variables: set[str]) -> tuple[set[str], set[str]]:
    """Expand tmp-fixture names through assignments, and collect names bound to a literal path."""
    tmp_variables = set(tmp_variables)
    literal_variables: set[str] = set()
    assignments = _assignments(node)
    while _apply_assignments(assignments, tmp_variables, literal_variables):
        pass
    return tmp_variables, literal_variables


def is_outside_literal(destination: ast.expr | None, tmp_variables: set[str], literal_variables: set[str]) -> bool:
    """Whether a write destination is fixed outside a tmp fixture, rather than derived or caller-supplied."""
    if destination is None or _name_ids(destination) & tmp_variables:
        return False
    return _is_literal_path(destination, literal_variables)


def _assignments(node: FunctionNode) -> list[tuple[list[str], ast.expr]]:
    """The simple assignments in a function body, as (bound names, assigned expression)."""
    assignments: list[tuple[list[str], ast.expr]] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Assign):
            assignments.append((_target_names(child.targets), child.value))
        elif isinstance(child, ast.AnnAssign) and child.value is not None:
            assignments.append((_target_names([child.target]), child.value))
        elif isinstance(child, ast.For):
            assignments.append((_target_names([child.target]), child.iter))
    return assignments


def _apply_assignments(
    assignments: list[tuple[list[str], ast.expr]], tmp_variables: set[str], literal_variables: set[str]
) -> bool:
    """Classify one round of assignments; whether any name gained a classification."""
    gained_any = False
    for targets, value in assignments:
        if _name_ids(value) & tmp_variables:
            gained = {name for name in targets if name not in tmp_variables}
            tmp_variables.update(gained)
            literal_variables.difference_update(gained)
        elif _is_literal_path(value, literal_variables):
            gained = {name for name in targets if name not in tmp_variables and name not in literal_variables}
            literal_variables.update(gained)
        else:
            gained = set()
        gained_any = gained_any or bool(gained)
    return gained_any


def _target_names(targets: list[ast.expr]) -> list[str]:
    """The plain names an assignment target binds, ignoring attribute and subscript targets."""
    names: list[str] = []
    for target in targets:
        if isinstance(target, ast.Name):
            names.append(target.id)
        elif isinstance(target, ast.Tuple | ast.List):
            names.extend(_target_names(list(target.elts)))
    return names


def _name_ids(expression: ast.expr) -> set[str]:
    """Every name mentioned anywhere in an expression."""
    return {child.id for child in ast.walk(expression) if isinstance(child, ast.Name)}


def _is_literal_path(expression: ast.expr, literal_variables: set[str]) -> bool:
    """Whether an expression is built only from literal path pieces, so it names a fixed outside path."""
    if isinstance(expression, ast.Constant):
        return isinstance(expression.value, str | bytes)
    if isinstance(expression, ast.Name):
        return expression.id in literal_variables
    if isinstance(expression, ast.Call):
        func = expression.func
        name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
        return (
            name in PATH_CONSTRUCTORS
            and bool(expression.args)
            and all(_is_literal_path(argument, literal_variables) for argument in expression.args)
        )
    if isinstance(expression, ast.BinOp):
        return _is_literal_path(expression.left, literal_variables) and _is_literal_path(
            expression.right, literal_variables
        )
    return False
