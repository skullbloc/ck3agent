#!/usr/bin/env bash
# Exercise install.ps1 / uninstall.ps1 under PowerShell on Linux (P7 prep; the real
# Windows run is P7). Needs pwsh (PWSH=<path>), a ck3agent wheel source tree (a
# release export: SRC=<dir with pyproject.toml>), the bridge DLL (DLL=<msacm32.dll>)
# and a ck3.exe of the pinned build (EXE=<ck3.exe>). The Windows-only parts
# (registry, Steam libraries) are bypassed with CK3AGENT_GAME_DIR; the rest runs
# as written: SHA256SUMS, the venv from bundled wheels, the identity check
# through ck3agent._pe, the DLL placement and its refusals, .mcp.json, uninstall.
set -Eeuo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
: "${PWSH:?PWSH=<pwsh>}" "${SRC:?SRC=<export tree>}" "${DLL:?DLL=<msacm32.dll>}" "${EXE:?EXE=<pinned ck3.exe>}"
# the pin of the supported build, in a release tree; elsewhere name it with PIN
pin="${PIN:-}"
if [ -z "$pin" ]; then
  for c in "$here/../../re/offsets/targets/1_21_2/windows/pinned_identity_target.h"; do
    [ -f "$c" ] && { pin="$c"; break; }
  done
fi
[ -f "$pin" ] || { echo "REFUSED: no pinned_identity_target.h (set PIN=<path>)"; exit 2; }
t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT
fail=0; ok() { echo "ok:   $*"; }; bad() { echo "FAIL: $*"; fail=$((fail+1)); }

python3 -m pip wheel --quiet --wheel-dir "$t/wheels" "$SRC" >/dev/null   # with its dependencies, as bundle_wheels.sh
python3 "$here/package_windows.py" --dll "$DLL" --wheels "$t/wheels" --wheels-unchecked --version 0.0.0-test \
  --pinned "$pin" --out "$t/r.zip" >/dev/null
(cd "$t" && python3 -m zipfile -e r.zip unz)
z="$t/unz/ck3agent-0.0.0-test-windows-x86_64"

game="$t/game"; mkdir -p "$game/binaries"; ln -s "$(readlink -f "$EXE")" "$game/binaries/ck3.exe"
export LOCALAPPDATA="$t/local"; mkdir -p "$LOCALAPPDATA/ck3agent"; echo log > "$LOCALAPPDATA/ck3agent/bridge.log"
export CK3AGENT_GAME_DIR="$game" CK3AGENT_DATA_DIR="$t/data" CK3AGENT_PLAY_DIR="$t/play"
mkdir -p "$t/from"; echo "raise SystemExit(9)" > "$t/from/pathlib.py"; cp "$t/from/pathlib.py" "$t/from/json.py"   # a folder with files named as Python's own
run() { (cd "$t/from" && "$PWSH" -NoProfile -NonInteractive -File "$@") >"$t/out.txt" 2>&1; }

if run "$z/install.ps1"; then ok "install on the pinned build"; else bad "install on the pinned build"; cat "$t/out.txt"; fi
cmp -s "$game/binaries/msacm32.dll" "$DLL" && ok "msacm32.dll placed beside ck3.exe" || bad "msacm32.dll not placed"
python3 - "$t/play/.mcp.json" <<'PY' && ok ".mcp.json names an existing ck3agent command" || bad ".mcp.json"
import json, os, sys
e = json.load(open(sys.argv[1]))["mcpServers"]["ck3"]
sys.exit(0 if os.path.exists(e["command"]) and e["args"] == ["serve"] and e.get("alwaysLoad") is True else 1)
PY
cmp -s "$t/play/CLAUDE.md" "$(ls "$t"/data/venv/lib/python3*/site-packages/ck3agent/protocol/CLAUDE.md | head -1)" \
  && ok "CLAUDE.md is the installed play protocol" || bad "CLAUDE.md"
python3 - "$t/play/.claude/settings.json" <<'PY' && ok "settings.json: ck3 tools allowed, MCP auto-background off" || bad "settings.json"
import json, sys
s = json.load(open(sys.argv[1]))
sys.exit(0 if "mcp__ck3" in s["permissions"]["allow"] and s["env"]["CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS"] == "0" else 1)
PY
grep -q '"identity_match": true' "$t/data/install.json" && ok "identity matched pin.json" || bad "identity match not recorded"
[ "$(head -c3 "$t/play/.mcp.json" | od -An -tx1 | tr -d ' ')" != "efbbbf" ] && ok ".mcp.json has no byte-order mark" || bad ".mcp.json starts with a BOM"

# a record of an earlier install that placed the bridge as version.dll
echo earlier > "$game/binaries/version.dll"
python3 - "$t/data/install.json" "$game/binaries/version.dll" <<'PY'
import hashlib, json, sys
r = json.load(open(sys.argv[1])); r.update(dll_path=sys.argv[2], dll_sha256=hashlib.sha256(open(sys.argv[2], "rb").read()).hexdigest())
json.dump(r, open(sys.argv[1], "w"))
PY
if run "$z/install.ps1" && [ ! -e "$game/binaries/version.dll" ]; then ok "the bridge under its earlier name is removed"; else bad "earlier name left"; fi
if run "$z/install.ps1"; then ok "reinstall over its own DLL"; else bad "reinstall over its own DLL"; fi

other="$t/other-build"; mkdir -p "$other/binaries"; cp "$DLL" "$other/binaries/ck3.exe"
if CK3AGENT_GAME_DIR="$other" run "$z/install.ps1"; then bad "another build accepted"; else
  grep -q "is not ck3.exe" "$t/out.txt" && ok "another build refused" || bad "refusal message"; fi
[ ! -e "$other/binaries/msacm32.dll" ] && ok "nothing placed beside the other build" || bad "a DLL was placed on refusal"

third="$t/foreign-dll"; mkdir -p "$third/binaries"; ln -s "$(readlink -f "$EXE")" "$third/binaries/ck3.exe"
echo foreign > "$third/binaries/msacm32.dll"
if CK3AGENT_GAME_DIR="$third" run "$z/install.ps1"; then bad "foreign msacm32.dll overwritten"; else
  [ "$(cat "$third/binaries/msacm32.dll")" = foreign ] && ok "a foreign msacm32.dll is left alone" || bad "foreign dll changed"; fi

echo tamper >> "$z/README.txt"
if run "$z/install.ps1"; then bad "a tampered zip installed"; else
  grep -q "does not match SHA256SUMS" "$t/out.txt" && ok "a tampered file is refused (SHA256SUMS)" || bad "tamper message"; fi

echo mine > "$t/data/notes.txt"
if run "$z/uninstall.ps1"; then ok "uninstall"; else bad "uninstall"; cat "$t/out.txt"; fi
[ ! -e "$game/binaries/msacm32.dll" ] && ok "msacm32.dll removed" || bad "msacm32.dll left"
[ "$(ls -A "$t/data")" = notes.txt ] && ok "a file of the user's in the data dir is kept, ours are gone" || bad "data dir: $(ls -A "$t/data")"
[ ! -e "$LOCALAPPDATA/ck3agent" ] && ok "the bridge's folder removed" || bad "the bridge's folder left"
python3 -c "import json,sys; sys.exit('ck3' in json.load(open('$t/play/.mcp.json'))['mcpServers'])" \
  && ok "ck3 entry removed from .mcp.json" || bad "ck3 entry left"
echo "$fail failures"; exit $((fail > 0))
