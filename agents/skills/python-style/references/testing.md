# Python Testing

Use `tsdd` to decide when to add or reuse tests, which behavior to cover, and the appropriate
verification level. The conventions below govern Python test tooling and structure.

- Use `pytest` as test framework
- Run tests using `uv run --frozen pytest`
- Use `anyio` for async tests
- Use `pytest-mock` for mocking (`mocker` fixture)
- `pytest`, `anyio`, and `pytest-mock` belong in the template's test dependency group
- Record a reproduced defect with `@pytest.mark.xfail(strict=True, reason="...")` and a comment
    naming the condition for removing the marker; `strict=True` fails the run when the test
    unexpectedly passes. Remove the marker in the change that fixes the defect.

## Property-Based Testing

Use Hypothesis when `tsdd` calls for a property; `hypothesis` belongs in the template's test
dependency group.

- Write a property with `@given` and strategies from `hypothesis.strategies`; shape the strategy
    to the input domain rather than discarding most generated inputs with `assume`
- Pin a counterexample that found a defect with `@example(...)` on the same test
- Keep the `.hypothesis/` example database out of version control

## Mutation Testing

The template has `mutmut` (3.x) in its test dependency group and a `[tool.mutmut]` table in
`pyproject.toml`. In a project created before that, add both with `uv add --group test mutmut`,
then run it.

- Configure `source_paths = ["src/"]`, and list in `also_copy` any other file the tests read:
    mutmut runs the tests inside a copy of the project under `mutants/`
- mutmut switches a mutant on only in a module imported under the name of its path from the
    project root (without a leading `src.`). Tests that load the code under another name, through a
    `sys.path` entry or `importlib.util.spec_from_file_location`, never run a mutant, and mutmut
    stops with a message that no recorded key matches
- mutmut has no Git diff mode: a run re-tests only the functions whose source changed since the
    previous run in the same `mutants/` directory. Scope a run to the changed module with a mutant
    name pattern: `uv run --frozen mutmut run "my_package.my_module*"`
- List survivors with `mutmut results`, inspect one with `mutmut show <mutant>`, or use
    `mutmut browse` to review and retest them
- Mutants and results live in `mutants/`; keep it out of version control
- The Claude Code sandbox on macOS denies `os.sysconf("SC_SEM_NSEMS_MAX")`, so `mutmut run` stops
    there with `PermissionError`; the run needs a shell outside that sandbox, such as CI or the
    user's terminal

## Formal Verification

For a direct SMT check of rule or regex overlap, contradiction, or a policy contradiction, use
`z3-solver` when the project adopts it — in the test dependency group — and assert on the
solver's witness or unsatisfiability rather than enumerating examples.

## Test Structure

- **Function-based by default**; class only for namespace grouping or `setup_method`/`teardown_method`
- **`@pytest.fixture`**: shared setup across 2+ tests, external resources, or teardown via `yield`; put in `conftest.py` when shared across files
- **Helper function**: prefer over fixture when arguments need to be passed or setup is lightweight
- **`@pytest.mark.parametrize`**: same logic with different inputs
- **Fixture scope**: default `function`; use `module`/`session` only when setup is expensive

Async test pattern:

```python
# conftest.py
import pytest


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# tests/test_xxx.py
import pytest


@pytest.mark.anyio
async def test_something() -> None:
    result = await some_async_func()
    assert result == expected
```
