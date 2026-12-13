"""Resolve workspace calls to the functions that define them, scoped to the defining module.

Impurity is keyed by (module path, qualified name), so same-named functions in different modules never
share categories. A plain call resolves in the caller's module, an imported call through the module it was
imported from, and a method call only when the receiver's class is known (`self`, `cls`, or a class defined
in the caller's module); a call on an unknown receiver reaches no workspace function.
"""

import ast
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef
FunctionId = tuple[Path | None, str]
CallContext = tuple[str, tuple[str, ...]]


@dataclass(slots=True)
class _Module:
    """One parsed source file with the import aliases its calls resolve through."""

    tree: ast.Module
    module_aliases: dict[str, str] = field(default_factory=dict)
    name_aliases: dict[str, str] = field(default_factory=dict)
    path: Path | None = None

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


@dataclass(slots=True)
class _FunctionContext:
    """A function node with its qualified name and the class and functions enclosing it."""

    node: FunctionNode
    qualname: str
    class_qualname: str
    function_parents: tuple[str, ...] = ()


@dataclass(slots=True)
class _CallGraph:
    """Impurity of every workspace function, keyed by its defining module and qualified name."""

    modules: list[_Module]
    defined: set[FunctionId] = field(default_factory=set)
    impure: dict[FunctionId, set[str]] = field(default_factory=dict)
    callees: dict[FunctionId, set[FunctionId]] = field(default_factory=dict)

    @classmethod
    def build(cls, modules: list[_Module], categories_of: Callable[[FunctionNode, _Module], set[str]]) -> _CallGraph:
        """Record every function's direct categories and callees, then propagate impurity through calls."""
        graph = cls(modules=list(modules))
        contexts = [(module, context) for module in modules for context in _function_nodes(module)]
        graph.defined = {(module.path, context.qualname) for module, context in contexts}
        for module, context in contexts:
            identity = (module.path, context.qualname)
            graph.impure.setdefault(identity, set()).update(categories_of(context.node, module))
            graph.callees.setdefault(identity, set()).update(graph._callees_of(context, module))
        while _propagate_one_round(graph.impure, graph.callees):
            pass
        return graph

    def propagated_categories(self, node: FunctionNode, module: _Module) -> set[str]:
        """Categories a function reaches through workspace calls resolved in its own module."""
        context = next((item for item in _function_nodes(module) if item.node is node), None)
        if context is None:
            return set()
        categories: set[str] = set()
        for callee in self._callees_of(context, module):
            categories.update(self.impure.get(callee, set()))
        return categories

    def _callees_of(self, context: _FunctionContext, module: _Module) -> set[FunctionId]:
        """Workspace functions called from one function, resolved in the module defining the caller."""
        found: set[FunctionId] = set()

        def visit(current: ast.AST, call_context: CallContext) -> None:
            """Visit a subtree keeping the class and enclosing-function qualnames at each call."""
            if isinstance(current, ast.ClassDef):
                prefix = call_context[1][-1] if call_context[1] else call_context[0]
                call_context = (_join_qualname(prefix, current.name), call_context[1])
            elif isinstance(current, FunctionNode) and current is not context.node:
                prefix = call_context[1][-1] if call_context[1] else call_context[0]
                call_context = (call_context[0], (*call_context[1], _join_qualname(prefix, current.name)))
            if isinstance(current, ast.Call):
                found.update(self._resolve(current, module, call_context))
            for child in ast.iter_child_nodes(current):
                visit(child, call_context)

        visit(context.node, (context.class_qualname, (*context.function_parents, context.qualname)))
        return found

    def _resolve(self, call: ast.Call, module: _Module, call_context: CallContext) -> set[FunctionId]:
        """The defining-module identities one call can reach; an unknown receiver reaches none."""
        target = call.func
        if isinstance(target, ast.Name):
            return self._plain_identities(target.id, module, call_context[1])
        if isinstance(target, ast.Attribute):
            return self._attribute_identities(target, module, call_context)
        return set()

    def _plain_identities(self, name: str, module: _Module, function_stack: tuple[str, ...]) -> set[FunctionId]:
        """The identity a plain-name call reaches: an imported origin, else the caller's module."""
        if name in module.name_aliases:
            return self._origin_identities(module.name_aliases[name])
        for parent in reversed(function_stack):
            identity = (module.path, f"{parent}.{name}")
            if identity in self.defined:
                return {identity}
        identity = (module.path, name)
        return {identity} if identity in self.defined else set()

    def _attribute_identities(
        self, target: ast.Attribute, module: _Module, call_context: CallContext
    ) -> set[FunctionId]:
        """The identity an attribute call reaches through its receiver, if the receiver is known."""
        root = target
        while isinstance(root, ast.Attribute):
            root = root.value
        if not isinstance(root, ast.Name):
            return set()
        dotted = module.dotted(target)
        if root.id in module.name_aliases or root.id in module.module_aliases:
            return self._origin_identities(dotted)
        if root.id in {"self", "cls"} and call_context[0]:
            identity = (module.path, _join_qualname(call_context[0], dotted.removeprefix(f"{root.id}.")))
        else:
            identity = (module.path, dotted)
        return {identity} if identity in self.defined else set()

    def _origin_identities(self, dotted: str) -> set[FunctionId]:
        """Identities an imported dotted path names, preferring the longest matching module name."""
        segments = dotted.split(".")
        candidates = [match for module in self.modules for match in self._logical_matches(module, segments)]
        if not candidates:
            return set()
        best_length = max(length for length, _ in candidates)
        return {identity for length, identity in candidates if length == best_length}

    def _logical_matches(self, module: _Module, segments: list[str]) -> list[tuple[int, FunctionId]]:
        """The (module-name length, identity) pairs one module's name matches in a dotted path."""
        logical = _logical_segments(module.path)
        if not logical or len(logical) >= len(segments):
            return []
        matches: list[tuple[int, FunctionId]] = []
        for start in range(len(segments) - len(logical)):
            if tuple(segments[start : start + len(logical)]) != logical:
                continue
            identity = (module.path, ".".join(segments[start + len(logical) :]))
            if identity in self.defined:
                matches.append((len(logical), identity))
        return matches


def _propagate_one_round(impure: dict[FunctionId, set[str]], callees: dict[FunctionId, set[FunctionId]]) -> bool:
    """Add each function's callees' categories to it; whether any function grew."""
    changed = False
    for name, called in callees.items():
        grown = set().union(*(impure.get(callee, set()) for callee in called)) if called else set()
        if not grown <= impure.setdefault(name, set()):
            impure[name] |= grown
            changed = True
    return changed


def _function_nodes(module: _Module) -> list[_FunctionContext]:
    """Every function in a module with its qualified name and enclosing class and functions."""
    found: list[_FunctionContext] = []

    def visit(body: list[ast.stmt], state: tuple[str, str, tuple[str, ...]]) -> None:
        """Visit one body, extending the qualified-name context for classes and nested functions."""
        qual_prefix, class_qualname, function_parents = state
        for statement in body:
            if isinstance(statement, ast.ClassDef):
                class_child = _join_qualname(qual_prefix, statement.name)
                visit(statement.body, (class_child, class_child, function_parents))
            elif isinstance(statement, FunctionNode):
                qualname = _join_qualname(qual_prefix, statement.name)
                found.append(_FunctionContext(statement, qualname, class_qualname, function_parents))
                visit(statement.body, (qualname, class_qualname, (*function_parents, qualname)))

    visit(module.tree.body, ("", "", ()))
    return found


def _join_qualname(prefix: str, name: str) -> str:
    """One qualified-name segment appended to its prefix."""
    return f"{prefix}.{name}" if prefix else name


def _logical_segments(path: Path | None) -> tuple[str, ...]:
    """The dotted module name a path is imported by, after its `src` or `tests` root."""
    if path is None:
        return ()
    parts = path.parts
    root_indexes = [index for index, part in enumerate(parts) if part in {"src", "tests"}]
    relative = parts[max(root_indexes) + 1 :] if root_indexes else parts[-1:]
    if relative and relative[-1] == "__init__.py":
        relative = relative[:-1]
    if not relative:
        return ()
    return (*relative[:-1], relative[-1].removesuffix(".py"))
