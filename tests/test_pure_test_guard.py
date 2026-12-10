"""An unmarked test is pure: it fails when it starts a process, uses the network, writes outside a temporary
directory, or runs past its budget, and the message names the `stateful` marker as the way out."""

import os
import textwrap
from pathlib import Path

import pytest

from tests.pure_test_guard import _OBSERVER, PureContract, writable_roots

pytest_plugins = ["pytester"]

SCRATCH = Path("/scratch")
CONTRACT = PureContract(budget_seconds=1.0, writable_roots=(SCRATCH,), stateful_fixtures=frozenset({"server"}))


@pytest.mark.parametrize(
    ("event", "arguments"),
    [
        pytest.param("subprocess.Popen", ("git", ["git", "status"], None, None), id="subprocess"),
        pytest.param("os.system", (b"true",), id="shell"),
        pytest.param("os.exec", ("/bin/true", ["true"], None), id="exec"),
        pytest.param("os.posix_spawn", ("/bin/true", ["true"], None), id="posix_spawn"),
        pytest.param("os.fork", (), id="fork"),
    ],
)
def test_starting_a_process_breaks_the_contract(event: str, arguments: tuple) -> None:
    assert "process" in (CONTRACT.breach(event, arguments) or "")


def test_a_process_breach_names_the_program() -> None:
    assert "git" in (CONTRACT.breach("subprocess.Popen", (None, ["git", "status"], None, None)) or "")


@pytest.mark.parametrize(
    ("event", "arguments"),
    [
        pytest.param("socket.connect", (object(), ("127.0.0.1", 80)), id="connect"),
        pytest.param("socket.bind", (object(), ("127.0.0.1", 0)), id="bind"),
        pytest.param("socket.getaddrinfo", ("example.com", 443, 0, 0, 0), id="name lookup"),
    ],
)
def test_using_the_network_breaks_the_contract(event: str, arguments: tuple) -> None:
    assert "network" in (CONTRACT.breach(event, arguments) or "")


@pytest.mark.parametrize(
    ("event", "arguments"),
    [
        pytest.param("open", ("/home/user/notes", "w", os.O_WRONLY | os.O_CREAT | os.O_TRUNC), id="open for writing"),
        pytest.param("open", ("/home/user/log", None, os.O_RDWR), id="os.open read-write"),
        pytest.param("open", ("/home/user/new", None, os.O_CREAT), id="create"),
        pytest.param("os.mkdir", ("/home/user/dir", 0o777, -1), id="mkdir"),
        pytest.param("os.remove", ("/home/user/notes", -1), id="remove"),
        pytest.param("os.rename", ("/scratch/a", "/home/user/a", -1, -1), id="rename out of scratch"),
        pytest.param("os.symlink", ("/scratch/a", "/home/user/link", -1), id="symlink"),
        pytest.param("os.chmod", ("/home/user/notes", 0o600, -1), id="chmod"),
        pytest.param("shutil.rmtree", (Path("/home/user/dir"), None), id="rmtree"),
    ],
)
def test_writing_outside_a_temporary_directory_breaks_the_contract(event: str, arguments: tuple) -> None:
    assert "/home/user/" in (CONTRACT.breach(event, arguments) or "")


@pytest.mark.parametrize(
    ("event", "arguments"),
    [
        pytest.param("open", ("/home/user/notes", "r", os.O_RDONLY), id="reading"),
        pytest.param("open", ("/scratch/out", "w", os.O_WRONLY | os.O_CREAT), id="writing in scratch"),
        pytest.param("os.mkdir", ("/scratch/a/b", 0o777, -1), id="mkdir in scratch"),
        pytest.param("open", (os.devnull, "w", os.O_WRONLY), id="the null device"),
        pytest.param("open", ("/repo/tests/__pycache__/x.pyc", None, os.O_WRONLY | os.O_CREAT), id="bytecode cache"),
        pytest.param("open", ("/repo/.hypothesis/examples/1", "wb", os.O_WRONLY | os.O_CREAT), id="hypothesis"),
        pytest.param("open", (3, "w", os.O_WRONLY), id="a descriptor"),
        pytest.param("compile", (b"", "<string>"), id="an unrelated event"),
    ],
)
def test_reading_temporary_writes_and_tool_caches_keep_the_contract(event: str, arguments: tuple) -> None:
    assert CONTRACT.breach(event, arguments) is None


def test_a_write_relative_to_a_directory_descriptor_is_judged_by_that_directory(tmp_path: Path) -> None:
    contract = PureContract(budget_seconds=1.0, writable_roots=(tmp_path / "scratch",), stateful_fixtures=frozenset())
    (tmp_path / "scratch").mkdir()
    outside = os.open(tmp_path, os.O_RDONLY)
    inside = os.open(tmp_path / "scratch", os.O_RDONLY)
    try:
        assert contract.breach("os.remove", ("victim", outside)) is not None
        assert contract.breach("os.remove", ("entry", inside)) is None
        assert contract.breach("os.rename", ("entry", "victim", inside, outside)) is not None
        assert contract.breach("os.rename", ("entry", "moved", inside, inside)) is None
    finally:
        os.close(outside)
        os.close(inside)


def test_an_operation_on_a_link_itself_is_judged_where_the_link_is(tmp_path: Path) -> None:
    scratch, outside = tmp_path / "scratch", tmp_path / "outside"
    scratch.mkdir()
    outside.mkdir()
    (outside / "into").symlink_to(scratch / "file")
    (scratch / "out").symlink_to(outside / "file")
    contract = PureContract(budget_seconds=1.0, writable_roots=(scratch,), stateful_fixtures=frozenset())
    assert contract.breach("os.remove", (str(outside / "into"), -1)) is not None
    assert contract.breach("os.rename", (str(scratch / "out"), str(scratch / "moved"), -1, -1)) is None
    assert contract.breach("open", (str(scratch / "out"), "w", os.O_WRONLY)) is not None


def test_a_parent_reached_through_a_link_is_resolved_before_its_dot_dot(tmp_path: Path) -> None:
    scratch, outside = tmp_path / "scratch", tmp_path / "outside"
    scratch.mkdir()
    (outside / "sub").mkdir(parents=True)
    (scratch / "link").symlink_to(outside / "sub")
    contract = PureContract(budget_seconds=1.0, writable_roots=(scratch,), stateful_fixtures=frozenset())
    assert contract.breach("os.remove", (f"{scratch}/link/../victim", -1)) is not None


@pytest.mark.parametrize(
    ("event", "arguments"),
    [
        pytest.param("os.chmod", (0o600, -1), id="fchmod"),
        pytest.param("os.utime", (None, None, -1), id="futimes"),
        pytest.param("os.chown", (-1, -1, -1), id="fchown"),
    ],
)
def test_a_change_through_a_file_descriptor_is_judged_by_its_file(
    tmp_path: Path, event: str, arguments: tuple
) -> None:
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (tmp_path / "outside").write_text("")
    (scratch / "inside").write_text("")
    contract = PureContract(budget_seconds=1.0, writable_roots=(scratch,), stateful_fixtures=frozenset())
    outside, inside = os.open(tmp_path / "outside", os.O_RDONLY), os.open(scratch / "inside", os.O_RDONLY)
    try:
        assert contract.breach(event, (outside, *arguments)) is not None
        assert contract.breach(event, (inside, *arguments)) is None
    finally:
        os.close(outside)
        os.close(inside)


def test_an_outer_watch_keeps_observing_after_an_equal_inner_one_ends(tmp_path: Path) -> None:
    contract = PureContract(budget_seconds=1.0, writable_roots=(tmp_path,), stateful_fixtures=frozenset())
    with _OBSERVER.watching(contract) as outer:
        with _OBSERVER.watching(contract):
            pass
        with pytest.raises(pytest.fail.Exception):
            _OBSERVER._dispatch("os.remove", ("/outside-the-temporary-directory/file", -1))
    assert outer.breaches


def test_a_relative_basetemp_is_fixed_where_the_session_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    roots = writable_roots("relative-basetemp")
    monkeypatch.chdir(tmp_path.parent)
    assert (tmp_path / "relative-basetemp").resolve() in roots
    assert all(root.is_absolute() for root in roots)


def test_a_body_over_the_budget_breaks_the_contract() -> None:
    assert CONTRACT.overrun(1.5) is not None
    assert CONTRACT.overrun(0.5) is None


GUARDED_CONFTEST = """
    from pathlib import Path

    import pytest

    from tests.pure_test_guard import PureContract, PureTestGuard

    SCRATCH = Path(__file__).parent / "scratch"


    @pytest.fixture
    def server():
        (SCRATCH / "started").touch()
        yield "started"


    @pytest.fixture
    def client(server):
        return server


    def pytest_configure(config):
        fixtures = frozenset({"server"})
        contract = PureContract(budget_seconds=0.05, writable_roots=(SCRATCH,), stateful_fixtures=fixtures)
        config.pluginmanager.register(PureTestGuard(contract), "pure_test_guard")
"""


@pytest.fixture
def suite(pytester: pytest.Pytester) -> pytest.Pytester:
    pytester.makeini("[pytest]\nmarkers =\n    stateful: may start processes, use the network, or write anywhere\n")
    pytester.makeconftest(textwrap.dedent(GUARDED_CONFTEST))
    (pytester.path / "scratch").mkdir()
    return pytester


def run_test(suite: pytest.Pytester, body: str, decorator: str = "") -> pytest.RunResult:
    imports = "import socket, subprocess, time\nfrom pathlib import Path\n\nimport pytest\n\n"
    source = f"{imports}{decorator}\ndef test_case():\n"
    suite.makepyfile(test_case=source + textwrap.indent(textwrap.dedent(body), "    "))
    return suite.runpytest_inprocess("-p", "no:cacheprovider")


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        pytest.param("subprocess.run(['true'])", "process", id="process"),
        pytest.param("socket.socket().connect(('127.0.0.1', 9))", "network", id="network"),
        pytest.param("(Path(__file__).parent / 'outside').write_text('x')", "outside", id="write"),
    ],
)
def test_an_unmarked_test_that_touches_state_fails_naming_the_marker(
    suite: pytest.Pytester, body: str, reason: str
) -> None:
    result = run_test(suite, body)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines([f"*{reason}*stateful*"])
    assert not (suite.path / "outside").exists()


def test_a_breach_the_test_swallows_still_fails_it(suite: pytest.Pytester) -> None:
    body = "try:\n    subprocess.run(['true'])\nexcept BaseException:\n    pass\n"
    run_test(suite, body).assert_outcomes(failed=1)


def test_an_unmarked_test_over_its_budget_fails_naming_the_marker(suite: pytest.Pytester) -> None:
    body = "start = time.process_time()\nwhile time.process_time() - start < 0.1:\n    pass\n"
    result = run_test(suite, body)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*budget*stateful*"])


def test_writing_in_a_temporary_directory_keeps_a_test_pure(suite: pytest.Pytester) -> None:
    run_test(suite, "(Path(__file__).parent / 'scratch' / 'out').write_text('x')").assert_outcomes(passed=1)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("(Path(__file__).parent / 'outside').write_text('x')", id="write"),
        pytest.param("start = time.process_time()\nwhile time.process_time() - start < 0.1:\n    pass\n", id="budget"),
    ],
)
def test_a_stateful_test_may_touch_state_and_run_long(suite: pytest.Pytester, body: str) -> None:
    run_test(suite, body, "@pytest.mark.stateful").assert_outcomes(passed=1)


def test_an_unmarked_test_using_a_stateful_fixture_fails_before_the_fixture_runs(suite: pytest.Pytester) -> None:
    suite.makepyfile(test_case="def test_direct(server):\n    pass\n\ndef test_through(client):\n    pass\n")
    result = suite.runpytest_inprocess("-p", "no:cacheprovider")
    result.assert_outcomes(errors=2)
    result.stdout.fnmatch_lines(["*server*stateful*"])
    assert not (suite.path / "scratch/started").exists()


def test_a_stateful_test_may_use_a_stateful_fixture(suite: pytest.Pytester) -> None:
    suite.makepyfile(test_case="import pytest\n\n@pytest.mark.stateful\ndef test_direct(server):\n    pass\n")
    suite.runpytest_inprocess("-p", "no:cacheprovider").assert_outcomes(passed=1)


def test_the_suite_holds_unmarked_tests_to_the_contract(pytester: pytest.Pytester) -> None:
    pytester.makeconftest("from tests.conftest import pytest_configure\n")
    pytester.makepyfile(test_case="import subprocess\n\ndef test_case():\n    subprocess.run(['true'])\n")
    result = pytester.runpytest_inprocess("-p", "no:cacheprovider")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*stateful*"])


@pytest.mark.parametrize("marker", ["integration", "needs_jev_lint"])
def test_a_marker_that_declares_a_process_makes_a_test_stateful(pytester: pytest.Pytester, marker: str) -> None:
    pytester.makeconftest("from tests.conftest import pytest_collection_modifyitems, pytest_configure\n")
    body = "(Path(__file__).parent / 'outside').write_text('x')"
    pytester.makepyfile(
        test_case=f"from pathlib import Path\n\nimport pytest\n\n@pytest.mark.{marker}\ndef test_case():\n    {body}\n"
    )
    pytester.runpytest_inprocess("-p", "no:cacheprovider").assert_outcomes(passed=1)
    pytester.runpytest_inprocess("-p", "no:cacheprovider", "-m", "not stateful").assert_outcomes(deselected=1)
