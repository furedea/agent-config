# Python Testing

Use `verification` to decide when to add or reuse tests, which behavior to cover, and the verification level.

- `pytest`, run via `uv run --frozen pytest`; `anyio` for async tests; `pytest-mock` (`mocker` fixture)
    for mocking. All three belong in the template's test dependency group.
- Reproduced defect: `@pytest.mark.xfail(strict=True, reason="...")` with a comment naming the condition
    for removing the marker; remove the marker in the change that fixes the defect.

## Property-Based Testing

Use Hypothesis (`hypothesis` in the test dependency group) when `verification` calls for a property:

- `@given` with strategies from `hypothesis.strategies`, shaped to the input domain rather than discarding
    most generated inputs with `assume`.
- Pin a defect counterexample with `@example(...)` on the same test; keep `.hypothesis/` out of version
    control.

## Mutation Testing

The template has `mutmut` (3.x) in its test dependency group and a `[tool.mutmut]` table in
`pyproject.toml`; in an older project add both with `uv add --group test mutmut`, then run it.

- `source_paths = ["src/"]`; list any other file the tests read in `also_copy` (mutmut runs the tests
    inside a copy under `mutants/`).
- A mutant switches on only in a module imported under its path from the project root (without a leading
    `src.`). Loading code via a `sys.path` entry or `importlib.util.spec_from_file_location` never runs a
    mutant, and mutmut stops reporting that no recorded key matches.
- No Git diff mode: a run re-tests only functions changed since the previous run in the same `mutants/`.
    Scope to the changed module: `uv run --frozen mutmut run "my_package.my_module*"`.
- `mutmut results` lists survivors, `mutmut show <mutant>` inspects one, `mutmut browse` reviews and
    retests them. Mutants and results live in `mutants/`; keep it out of version control.
- On macOS the Claude Code sandbox denies `os.sysconf("SC_SEM_NSEMS_MAX")`, so `mutmut run` stops there
    with `PermissionError`; run it in a shell outside that sandbox (CI or the user's terminal).

## Formal Verification

For a direct SMT check of rule/regex overlap, contradiction, or a policy contradiction, use `z3-solver`
when the project adopts it (test dependency group) and assert on the solver's witness or
unsatisfiability rather than enumerating examples.

## Test Structure

- Function-based by default; a class only for namespace grouping or `setup_method`/`teardown_method`.
- `@pytest.fixture` only for setup shared across 2+ tests, external resources, or teardown via `yield`
    (in `conftest.py` when shared across files); default scope `function`, `module`/`session` only for
    expensive setup. Prefer a helper function when arguments must be passed or setup is lightweight.
- `@pytest.mark.parametrize` for the same logic with different inputs.

Async tests (`anyio_backend` fixture in `conftest.py`):

```python
@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_something() -> None:
    result = await some_async_func()
    assert result == expected
```
