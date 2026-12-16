# Python Code Conventions

## Functions and Formatting

- Single-purpose functions; prefer Pythonic syntax (comprehensions, `with` statements).
- Let `ruff format` decide quotes and operator spacing; do not hand-format against it.

## Logging

- Log extensively where failures would be hard to diagnose (file references, before and after `raise`).
- Configure handlers and formatters only at the entry point; library code only calls
    `logging.getLogger(__name__)`.
- The default formatter does not print `extra` values: configure an entry-point formatter that includes
    them (`python-json-logger` for machine-read logs, a key=value formatter for human-read logs).

## Naming

- Constants: `SCREAMING_SNAKE_CASE` — meaningful string literals are module-level constants (two blank
    lines after imports, and around global definitions), not inline literals.
- Getters: name of the output variable.
- Files are named for the domain/action they represent, not a role suffix: `retrieval.py` over
    `retriever.py`, `prompt.py` over `prompt_builder.py`. `-er`/`-or` suffixes belong on class names
    (e.g. `class Retriever`), not file names.

## Layout and Imports

- One element per line for lists/dicts with 3+ items or long expressions, trailing comma on the last
    element; align continuation indentation with the previous element for parallel objects. Do not sacrifice
    readability for brevity.

```python
sections = [
    problem_statement,
    *_file_sections(files),
    "Please output a unified diff patch.",
]
```

- Imports: avoid `from ... import ...` unless the name is self-explanatory (`Enum`, `Path`) or the module
    path is so long that `module.name` at call sites becomes unwieldy (e.g.
    `from swebench.inference.make_datasets.utils import extract_diff`); avoid `as` aliases unless clarity
    requires them.

## Comments and Docstrings

- Comments on their own line above the relevant code, for non-obvious choices (algorithm params, fallback
    behavior, encoding handling).
- Docstrings at module, class, method, and function level, with one blank line between sections
    (summary, detail, `Args`, `Returns/Yields`, `Raises`):

```python
def function_name(arg1: int, arg2: str) -> bool:
    """Function functionality summary.

    (Detailed function functionality.)

    Args:
        arg1: Argument description
        arg2: Argument description

    Returns/Yields:
        Return value description

    Raises:
        ErrorType: Error description

    (see details at: URL)
    """
```
