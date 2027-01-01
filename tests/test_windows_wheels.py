"""installer/windows/package_windows.py refuses a zip whose wheels would not install on Windows: requirements are read
with Windows' markers, whatever system packs the zip."""
import importlib.util
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("packaging")
SCRIPT = Path(__file__).resolve().parents[1] / "installer" / "windows" / "package_windows.py"


@pytest.fixture(scope="module")
def pw():
    spec = importlib.util.spec_from_file_location("package_windows", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def wheel(d, name, version="1.0", tag="py3-none-any", needs=()):
    p = d / f"{name}-{version}-{tag}.whl"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr(f"{name}-{version}.dist-info/METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
                   + "".join(f"Requires-Dist: {n}\n" for n in needs))
    return p


def test_a_windows_only_requirement_with_no_wheel_is_named(pw, tmp_path):
    w = [wheel(tmp_path, "ck3agent", needs=["lib"]),
         wheel(tmp_path, "lib", needs=['pywin32>=310; sys_platform == "win32"', 'uvloop; sys_platform != "win32"'])]
    assert pw.missing_wheels(w, ("3.12",)) == ["Python 3.12: pywin32>=310"]
    w.append(wheel(tmp_path, "pywin32", "312", "cp312-cp312-win_amd64"))
    assert pw.missing_wheels(w, ("3.12",)) == []
    assert pw.missing_wheels(w, ("3.12", "3.13")) == ["Python 3.13: pywin32>=310"]      # one Python's wheel is not another's


def test_a_wheel_for_another_system_or_too_old_does_not_count(pw, tmp_path):
    w = [wheel(tmp_path, "ck3agent", needs=["core==2.0"]), wheel(tmp_path, "core", "2.0", "cp312-cp312-manylinux_2_17_x86_64"),
         wheel(tmp_path, "core", "1.0", "cp312-cp312-win_amd64")]
    assert pw.missing_wheels(w, ("3.12",)) == ["Python 3.12: core==2.0"]


def test_an_extra_is_followed_only_when_asked_for(pw, tmp_path):
    lib = wheel(tmp_path, "lib", needs=['crypto; extra == "sec"'])
    assert pw.missing_wheels([wheel(tmp_path, "ck3agent", needs=["lib"]), lib], ("3.12",)) == []
    assert pw.missing_wheels([wheel(tmp_path, "ck3agent", "1.1", needs=["lib[sec]"]), lib], ("3.12",)) == ["Python 3.12: crypto"]


@pytest.mark.parametrize("script", ["install.ps1", "uninstall.ps1"])
def test_the_scripts_avoid_two_traps_of_windows_powershell(script):
    """Windows PowerShell 5.1 drops double quotes from a program's arguments, and a program whose output goes to
    `Select-Object -First` is stopped there and leaves a failing exit code."""
    import re
    text = (SCRIPT.parent / script).read_text(encoding="utf-8")
    code = "\n".join(re.sub(r"\s#.*$", "", l) for l in text.splitlines() if not l.lstrip().startswith("#"))
    for m in re.finditer(r"(?m)^\$\w*[pP]robe = '(.*(?:\n\s+'.*)?)", code):
        assert '"' not in m.group(1), m.group(0)
    assert not re.search(r"&\s*\$\w+[^\n|]*\|\s*Select-Object\s+-First", code)


def test_a_library_that_names_the_build_computer_or_is_a_debug_build_is_refused(pw):
    assert pw.build_faults(b"MZ" + b"\0" * 64) == []
    assert pw.build_faults(("/ho" "me/someone/tree/a.h").encode("utf-16-le"))
    assert pw.build_faults(b"C:\\Us" b"ers\\someone\\a.pdb")
    assert pw.build_faults(b"_wassert") == ["it is a Debug build"]


def test_the_zip_carries_every_licence_file_its_notice_points_to(pw, tmp_path, monkeypatch):
    root = SCRIPT.parents[2]
    (tmp_path / "w").mkdir()
    wheel(tmp_path / "w", "ck3agent")
    dll = tmp_path / "msacm32.dll"
    dll.write_bytes(b"MZ" + b"\0" * 58 + (64).to_bytes(4, "little") + b"PE\0\0" + b"\0" * 400)
    pin = root / "re/offsets/targets/1_21_2/windows/pinned_identity_target.h"
    monkeypatch.setattr("sys.argv", ["package_windows.py", "--dll", str(dll), "--wheels", str(tmp_path / "w"), "--version", "1.0",
                                     "--pinned", str(pin), "--out", str(tmp_path / "o.zip"), "--wheels-unchecked"])
    assert pw.main() == 0
    with zipfile.ZipFile(tmp_path / "o.zip") as z:
        got = {n.split("/", 1)[1]: z.read(n) for n in z.namelist()}
    notice = got["NOTICE"].decode()
    for name in ("LICENSE", "LICENSE-docs", "REUSE.toml", "THIRD_PARTY_LICENSES.md"):
        assert name in notice and got[name] == (root / name).read_bytes(), name
    licences = {f"LICENSES/{p.name}" for p in (root / "LICENSES").iterdir()}
    assert licences and licences <= set(got)
