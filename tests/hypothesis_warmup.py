"""Register Hypothesis' PRNG before any test body is measured."""

try:
    import hypothesis
    import hypothesis.strategies
except ImportError:  # tests/host runs under an interpreter that carries only pytest.
    hypothesis = None


def register_prng() -> None:
    """Run one derandomized example, which registers the process PRNG.

    Hypothesis collects the whole process's garbage when it registers that PRNG
    (`hypothesis.internal.entropy.register_random`), and that pass costs what the heap this process has
    accumulated costs. The property test that ran first would pay it inside its own pure-test CPU budget, so the
    session calls this in fixture setup, which no budget covers.
    """
    if hypothesis is None:
        return

    @hypothesis.settings(max_examples=1, deadline=None, derandomize=True, database=None)
    @hypothesis.given(hypothesis.strategies.none())
    def run_one_example(_value: None) -> None:
        """The drawn value carries no assertion; running it registers the PRNG."""

    run_one_example()
