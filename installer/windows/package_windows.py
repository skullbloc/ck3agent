#!/usr/bin/env python3
"""Build the ck3agent Windows release zip (ADR 0001, phase P7 prep).

    package_windows.py --dll msacm32.dll --wheels <dir> --version 2026.11.0 \\
        --pinned re/offsets/targets/1_21_2/windows/pinned_identity_target.h --out ck3agent-<v>-windows-x86_64.zip

Layout (one top directory, ck3agent-<v>-windows-x86_64/):
  msacm32.dll      the bridge (the proxy DLL built with the bridge core)
  wheels/          ck3agent and its dependencies, for pip --no-index (bundle_wheels.sh; checked as Windows would)
  install.ps1, uninstall.ps1, README.txt
  VERSION          the release version
  LICENSE, NOTICE, THIRD_PARTY_LICENSES.md, and what NOTICE points to: LICENSE-docs, REUSE.toml, LICENSES/
  pin.json         the ONE build this release supports, read from the same
                   header the DLL's identity gate is compiled from
                   (codeview_hex = GUID+age, size_of_image), so the installer and
                   the gate cannot disagree
  SHA256SUMS       every other file, checked by install.ps1 before anything else

Signing (P7): msacm32.dll must be Authenticode-signed before it is zipped. That
needs a maintainer's code-signing certificate and is not done here: --require-signed
refuses an unsigned DLL (a PE with no certificate table) so a release run cannot
ship one by accident.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
#: NOTICE and the files it points to
LICENCE_FILES = ("LICENSE", "NOTICE", "THIRD_PARTY_LICENSES.md", "LICENSE-docs", "REUSE.toml",
                 "LICENSES/LicenseRef-Paradox-Interactive-game-files.txt")


def read_pin(path: Path) -> dict:
    src = path.read_text()

    def s(name: str) -> str:
        m = re.search(name + r'\s*=\s*((?:"[^"]*"\s*)+);', src)
        if not m:
            raise SystemExit(f"{path}: {name} not found")
        return "".join(re.findall(r'"([^"]*)"', m.group(1)))

    def n(name: str) -> int:
        m = re.search(name + r"\s*=\s*(0x[0-9A-Fa-f]+|\d+)", src)
        if not m:
            raise SystemExit(f"{path}: {name} not found")
        return int(m.group(1), 0)

    label = s("kLabel")
    branch = re.search(r"Steam branch ([0-9.]+)", label)
    return {"label": label, "codeview_hex": s("kCodeViewHex").lower(), "size_of_image": n("kSizeOfImage"),
            "image_sha256": s("kImageSha256").lower(), "steam_branch": branch.group(1) if branch else ""}


def signed(dll: Path) -> bool:
    """True if the PE has an Authenticode certificate table (data directory 4)."""
    b = dll.read_bytes()
    e = struct.unpack_from("<I", b, 0x3C)[0]
    opt = e + 24
    magic = struct.unpack_from("<H", b, opt)[0]
    dd = opt + (112 if magic == 0x20B else 96)
    rva, size = struct.unpack_from("<II", b, dd + 4 * 8)
    return size > 0


def build_faults(dll: bytes) -> list[str]:
    """What shows that a DLL is not a release build: the build computer's folders (as bytes or as wide text), or a
    Debug build, whose asserts end the player's game (it links the runtime's assert dialog)."""
    out = []
    for word in ("/home/", "/root/", "\\Users\\", "/Users/"):
        if word.encode() in dll or word.encode("utf-16-le") in dll:
            out.append(f"it names a folder of the computer it was built on ({word})")
    if "Assertion failed!".encode("utf-16-le") in dll or b"_wassert" in dll:
        out.append("it is a Debug build")
    return out


PYTHONS = ("3.11", "3.12", "3.13", "3.14")


def missing_wheels(whl: list[Path], pythons=PYTHONS) -> list[str]:
    """What `pip install --no-index ck3agent` would not find on 64-bit Windows, per supported Python: every requirement,
    its markers read as Windows reads them, needs a wheel here that fits its version and that Python."""
    from email.parser import Parser

    from packaging.markers import default_environment
    from packaging.requirements import Requirement
    from packaging.tags import compatible_tags, cpython_tags
    from packaging.utils import canonicalize_name, parse_wheel_filename

    have: dict[str, list] = {}
    for w in whl:
        name, version, _build, tags = parse_wheel_filename(w.name)
        with zipfile.ZipFile(w) as z:
            meta = next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))
            needs = Parser().parsestr(z.read(meta).decode("utf-8")).get_all("Requires-Dist") or []
        have.setdefault(name, []).append((version, tags, [Requirement(r) for r in needs]))
    out = []
    for py in pythons:
        v = tuple(int(x) for x in py.split("."))
        env = {**default_environment(), "sys_platform": "win32", "platform_system": "Windows", "os_name": "nt",
               "platform_machine": "AMD64", "python_version": py, "python_full_version": py + ".0", "extra": "",
               "implementation_name": "cpython", "platform_python_implementation": "CPython"}
        fit = set(cpython_tags(v, platforms=["win_amd64"])) | set(compatible_tags(v, f"cp{v[0]}{v[1]}", ["win_amd64"]))
        todo, seen = [(Requirement("ck3agent"), frozenset())], set()
        while todo:
            req, extras = todo.pop()
            if req.marker and not any(req.marker.evaluate({**env, "extra": e}) for e in extras or {""}):
                continue
            name = canonicalize_name(req.name)
            key = (name, str(req.specifier), frozenset(req.extras))
            if key in seen:
                continue
            seen.add(key)
            ok = [h for h in have.get(name, []) if h[1] & fit and req.specifier.contains(h[0], prereleases=True)]
            if not ok:
                out.append(f"Python {py}: {req.name}{req.specifier}")
                continue
            todo += [(r, frozenset(req.extras) | {""}) for r in max(ok, key=lambda h: h[0])[2]]
    return sorted(set(out))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dll", required=True); ap.add_argument("--wheels", required=True)
    ap.add_argument("--version", required=True); ap.add_argument("--pinned", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--require-signed", action="store_true", help="refuse an unsigned msacm32.dll (release runs)")
    ap.add_argument("--wheels-unchecked", action="store_true",
                    help="do not check that the wheels install on Windows (for the installer's test on Linux, never a release)")
    a = ap.parse_args()
    dll, wheels = Path(a.dll), Path(a.wheels)
    if a.require_signed and not signed(dll):
        raise SystemExit(f"{dll} has no Authenticode signature (--require-signed)")
    if not a.wheels_unchecked and (bad := build_faults(dll.read_bytes())):
        raise SystemExit(f"{dll}: " + "; ".join(bad))
    whl = sorted(wheels.glob("*.whl"))
    if not any(w.name.startswith("ck3agent-") for w in whl):
        raise SystemExit(f"no ck3agent wheel in {wheels}")
    if not a.wheels_unchecked and (gap := missing_wheels(whl)):
        raise SystemExit("the zip would not install on Windows, no wheel for: " + "; ".join(gap))
    top = f"ck3agent-{a.version}-windows-x86_64"
    files: dict[str, bytes] = {
        "msacm32.dll": dll.read_bytes(),
        "install.ps1": (HERE / "install.ps1").read_bytes(),
        "uninstall.ps1": (HERE / "uninstall.ps1").read_bytes(),
        "README.txt": (HERE / "README.txt").read_bytes(),
        "VERSION": (a.version + "\n").encode(),
        **{n: (HERE.parents[1] / n).read_bytes() for n in LICENCE_FILES},
        "pin.json": (json.dumps(read_pin(Path(a.pinned)), indent=1) + "\n").encode(),
    }
    for w in whl:
        files[f"wheels/{w.name}"] = w.read_bytes()
    sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items()))
    files["SHA256SUMS"] = sums.encode()
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            z.writestr(f"{top}/{name}", data)
    print(f"{a.out}: {len(files)} files, dll signed={signed(dll)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
