"""own_pace: both ways of starting the server raise it on Windows before the slow imports, and nothing else is touched."""
import ast
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import own_pace  # noqa: E402


class Api:
    def __init__(self, answer=1):
        self.asked, self.answer = [], answer

    def GetCurrentProcess(self):
        return -1

    def SetPriorityClass(self, process, cls):
        self.asked.append((process, cls))
        return self.answer


def test_on_windows_it_asks_for_above_normal_and_for_itself_only():
    api = Api()
    assert own_pace.keep_pace("nt", api) is True and api.asked == [(-1, 0x8000)]
    assert own_pace.keep_pace("nt", Api(0)) is False         # refused: the server runs on


def test_elsewhere_nothing_is_asked():
    api = Api()
    assert own_pace.keep_pace("posix", api) is False and api.asked == []


def test_the_trace_names_the_function_and_is_off_unless_asked(tmp_path, monkeypatch):
    monkeypatch.delenv(own_pace.TRACE_ENV, raising=False)
    assert own_pace.trace() is False
    at, stop = tmp_path / "t.txt", threading.Event()
    assert own_pace.trace(str(at), every=0.02, stop=stop) is True
    until = time.monotonic() + 5
    while time.monotonic() < until and not (at.is_file() and at.read_text()):
        time.sleep(0.01)
    stop.set()
    assert "test_the_trace_names_the_function" in at.read_text().splitlines()[0]


def _line_of_first(tree, wanted):
    return min(n.lineno for n in ast.walk(tree) if wanted(n))


def _calls(n):
    return isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "keep_pace"


def test_the_module_run_by_its_path_asks_before_it_imports_the_server():
    tree = ast.parse((HERE / "mcp_server.py").read_text(encoding="utf-8"))
    slow = _line_of_first(tree, lambda n: isinstance(n, ast.ImportFrom) and (n.module or "").startswith("mcp"))
    assert _line_of_first(tree, _calls) < slow


def test_the_command_asks_before_it_serves():
    for at in (HERE.parent / "_windows.py", HERE.parents[1] / "release" / "overlay" / "ck3agent" / "_windows.py"):
        if at.is_file():
            tree = ast.parse(at.read_text(encoding="utf-8"))
            main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
            assert _line_of_first(main, _calls) < _line_of_first(main, lambda n: isinstance(n, ast.ImportFrom) and n.module == "cli")
            return
    raise AssertionError("_windows.py was not found")
