# ck3agent

[![CI](https://github.com/skullbloc/ck3agent/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/skullbloc/ck3agent/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/skullbloc/ck3agent?include_prereleases)](https://github.com/skullbloc/ck3agent/releases)
[![Code: Apache-2.0](https://img.shields.io/badge/code-Apache--2.0-blue.svg)](LICENSE)
[![Docs: CC BY 4.0](https://img.shields.io/badge/docs-CC_BY_4.0-lightgrey.svg)](LICENSE-docs)

Let Claude play Crusader Kings III. A library loaded into the game exposes its
state to Claude through MCP, the protocol Claude uses to call tools. Claude
sets a ruler's strategy. The game's own AI carries it out.

## What you get

- **Watch Claude rule.** Load an observer save; Claude takes a ruler, plays it and explains each move. You interrupt and redirect it in plain language.
- **Play against Claude (experimental).** Load your own campaign; Claude takes an AI rival or neighbour and plays it between your moves while you keep your character. Claude can never take your character. This mode has had one end-to-end test so far.
- **Run it unattended.** `ck3agent run` plays a goal for N cycles and records a transcript and a manifest.
- **Several rulers at once.** One Claude, one session, one posture per ruler; the same game clock. Off by default: start the server with `CK3_CAMPAIGN_MULTI_REALM=1`.

## What you need

- Linux x86_64 with glibc 2.34 or newer: Ubuntu 22.04 or later, Debian 12 or later, Fedora (tested on 44), Arch.
- Crusader Kings III 1.21.2, the native Linux build from Steam.
- Or 64-bit Windows 10 or 11 with the Steam game 1.21.2: follow [on Windows](docs/windows.md) instead of the steps below.
- Python 3.11 or newer.
- [Claude Code](https://docs.claude.com/en/docs/claude-code) and a Claude plan or API key. Every round of play (a cycle: observe, decide, act, let a game month pass) is a paid model call, about $0.20 to $2 at API prices depending on how much Claude reads; an evening of play is a few dollars, and a subscription plan counts it against your usage limit.

## Will it work for me?

| You have | Works? |
|----------|--------|
| Linux, native Steam package, CK3 1.21.2 | Yes |
| CK3 updated past 1.21.2 | Not until a matching release. See [Your game updated](docs/supported-versions.md). |
| Flatpak or Snap Steam | No. See [troubleshooting](docs/troubleshooting.md#flatpak-or-snap-steam). |
| Steam Deck | Untested. |
| The Windows build under Proton | No. On Linux ck3agent supports the native Linux build only. |
| Windows 10 or 11, 64-bit, Steam, CK3 1.21.2 | Yes, new in this version and tried on one Windows 11 computer, without the game's expansions. A few calls are missing: see [on Windows](docs/windows.md). |
| macOS | No. |
| Ironman, achievements, multiplayer | No. Single-player, non-Ironman saves only. |

## Install

On Windows: [installing on Windows](docs/windows.md). On Linux:

```bash
sha256sum -c SHA256SUMS --ignore-missing     # in the download directory
tar xzf ck3agent-2026.12.13-linux-x86_64.tar.gz && cd ck3agent-2026.12.13-linux-x86_64
./install.sh                                 # installs the bridge and the ck3agent command
```

`SHA256SUMS` is not signed. The release workflow also records build-provenance
attestations with GitHub: they are stored by GitHub, not attached to the release
as files. [Getting started](docs/getting-started.md#1-download-and-verify)
shows the `gh attestation verify` command that checks them.

Before you launch: have a non-Ironman single-player save ready. `ck3agent
launch` gives the game its own user-data directory,
`~/.local/state/ck3agent/game/` (`ck3agent config` prints it): the save is
copied there, and the game's saves and autosaves land there. Most of your own
`~/.local/share/Paradox Interactive/Crusader Kings III/` is linked into it, not
copied ([below](#what-it-touches-on-your-machine)). Claude cannot play your
character: use an observer save (start a new game, choose **Observe**, save),
or let Claude take an AI ruler in your own campaign.
[Getting started](docs/getting-started.md) covers both.

```bash
ck3agent launch --continue      # the save CK3 played last, copied; --save PATH loads a specific one
cd ~/ck3agent-play && claude
```

The first `--continue` loads the save your own CK3 played last. If your CK3
names none, or that file is gone, `launch` stops before starting the game and
asks for `--save PATH`. Later `--continue` launches continue the launched
game's own last save.

## What it touches on your machine

On Windows it works differently; that is the last point of this list.

- **How it loads (Linux).** `ck3agent launch` starts the game binary directly, not
  through Steam's Play button or the Paradox launcher, with the bridge library
  first in `LD_PRELOAD`. The library runs inside the game process and reads and
  writes the game's memory from there: no ptrace, no separate injector.
- **Your game is left alone, with one exception (Linux).** ck3agent writes nothing
  into the game's install directory or into your own CK3 user-data directory,
  and Steam's library list is only read, to find the game. The first `launch`
  builds the launched game's own user-data directory from yours: your settings
  files are copied, and every other directory of yours (`mod/` and any other)
  is linked, not copied, except the ones the launched game keeps for itself:
  `save games`, `logs`, `crashes`, `dumps`, `exceptions`, `cache`,
  `shadercache`, `player` and `pops_filestorage`. Anything the launched game
  writes into a linked directory lands in your own CK3 folder. Started from
  Steam as usual, the game runs as it always did, without the library. `ck3agent setup` prints an
  `LD_PRELOAD=... %command%` Steam launch option but never sets it; if you add
  it yourself, the library loads whenever Steam starts the game.
- **Network.** The bridge connects to nothing. On Linux it listens on a Unix
  socket (mode 0600) in your private runtime directory and refuses peers that
  are not your user; on Windows on a port of 127.0.0.1, for callers that know
  the token it writes to your `%LOCALAPPDATA%\ck3agent`. The MCP server talks to Claude Code over stdio, so it opens no
  port. The one it can open is the optional `ck3agent serve --transport http`
  (for Claude Desktop), which has **no authentication**: it binds to 127.0.0.1
  by default and refuses any address that is not loopback (`127.0.0.1`,
  `localhost` or `::1`) unless you pass `--allow-remote`. Reach it through an
  SSH tunnel. See [SECURITY.md](SECURITY.md).
- **Downloads.** `install.sh` installs from the wheels bundled in the release,
  offline. When those do not cover your Python version, it falls back to the
  Python package index to fetch the dependencies.
- **On Windows** the installer puts one file beside the game,
  `binaries\msacm32.dll`, and the game loads it at every start, also when you
  play without Claude: run `uninstall.ps1` when you do not want that. The game
  is started from Steam as usual and uses your own CK3 folder, so the saves of
  a game Claude played in lie among yours, and its autosaves too. The rest is
  in `%LOCALAPPDATA%\ck3agent` (the command, a record of the install, the
  bridge's log, port and token, copies of the game's script files, about
  105 MB) and `%USERPROFILE%\ck3agent-play`.

What install and play write on Linux (the XDG variables move them;
[files and paths](docs/reference/files-and-paths.md) has the full list):

| What | Where | Written by |
|------|-------|------------|
| the `ck3agent` command | a pipx venv, or a venv under `~/.local/share/ck3agent/`, linked as `~/.local/bin/ck3agent` | `install.sh` |
| the bridge library | `~/.local/share/ck3agent/lib/libck3_bridge.so` | `install.sh` |
| config | `~/.config/ck3agent/config.toml` | `ck3agent setup` |
| play directory: `.mcp.json`, `CLAUDE.md`, `.claude/settings.json`, `runs/` | `~/ck3agent-play` | `ck3agent setup`, `ck3agent run` |
| the launched game's own user-data directory: the saves Claude played, autosaves, a copy of your settings, about 600 MB of shader cache | `~/.local/state/ck3agent/game/` | `ck3agent launch`, the game |
| game output and the last launch record | `~/.local/share/ck3agent/logs/`, `~/.local/share/ck3agent/state/` | `ck3agent launch` |
| bridge socket and log | `$XDG_RUNTIME_DIR/ck3agent/` (fallbacks in files and paths) | the bridge |

## Uninstall

On Windows run `uninstall.ps1` from the unpacked zip
([what it leaves](docs/windows.md#remove-it)). On Linux:

```bash
./uninstall.sh          # from the unpacked release: removes the package and all of ~/.local/share/ck3agent
./uninstall.sh --purge  # also removes ~/.config/ck3agent, and asks before deleting ~/ck3agent-play
```

Neither removes `~/.local/state/ck3agent/game/`: it holds the saves Claude
played. Delete it by hand when you no longer want them. Neither removes the
bridge's runtime directory: normally `$XDG_RUNTIME_DIR/ck3agent/`, which is
usually cleared at logout, but without `XDG_RUNTIME_DIR` it is
`/run/user/<uid>/ck3agent/` or, when that does not exist,
`~/.local/state/ck3agent/` itself (`agent.sock`, `bridge.log`,
`telemetry/action_log.jsonl`); delete those by hand. `--purge` removes only
the default config directory: a config you moved with `CK3AGENT_CONFIG` stays,
and so does the play directory it names. If you added the `LD_PRELOAD` launch
option in Steam, remove it there.

## Questions

**Which Claude models work?** Games have been recorded with Claude Opus 5.5
(`claude-opus-5-5`) and Claude Fable 5.2 (`claude-fable-5-2`). Other models
are untested.

**What does a whole game cost?** These are measurements of specific
unattended games, not a promise: the cost Claude Code reported at API prices.
They were measured under a benchmark harness that starts a fresh Claude Code
session each turn, not under `ck3agent run`, which keeps one session and
resumes it. Costs under `ck3agent run` have not been measured and may differ.

- 30-year games, Claude Opus 5.5: 40 games cost a median of $9.62 each
  (range $6.38 to $13.12).
- 100-year games, Claude Fable 5.2: three games cost $78.54, $131.74 and
  $194.73.

Interactive play costs more per cycle, because the conversation grows and is
resent each cycle ([time and cost](docs/claude-code.md#time-and-cost)). A full
game played interactively has not been measured.

**Mods and DLC?** The first `launch` links your `mod/` folder (with your other
directories) into the launched game's directory and copies your `dlc_load.json` (the mods and DLC you enabled)
once; later changes in your own CK3 folder are not picked up until you delete
that copy. Playing with mods enabled is untested, and so is whether DLC needs
the Steam client running when the game is started directly. A mod that replaces
the cost block of a war is not noticed: the price told is by the game's own block.

**Steam Cloud?** Untested. The launched game saves into
`~/.local/state/ck3agent/game/save games/`, not into your own CK3 folder.

**Can a save Claude played go back into my normal game?** Untested. It is an
ordinary `.ck3` file, but loading one in the game started without ck3agent has
not been tried.

**How do I stop Steam updating the game past 1.21.2?**
[Your game updated](docs/supported-versions.md#steps) lists the Steam settings
to use. Those steps have not been tested, and whether Steam offers a 1.21.2
branch is untested. `ck3agent launch` starts the game directly, never through
Steam's Play button.

## Documentation

| Page | For |
|------|-----|
| [Getting started](docs/getting-started.md) | install, launch, choose the ruler, first session |
| [Claude Code](docs/claude-code.md) | interactive play, time and cost, stopping |
| [Claude Desktop](docs/claude-desktop.md) | Desktop instead of Claude Code |
| [Scripted runs](docs/scripted-runs.md) | unattended runs with a recorded manifest |
| [Troubleshooting](docs/troubleshooting.md) | symptom, then fix |
| [All docs](docs/README.md) | reference, research, architecture, glossary |

## Help and contributing

Something broke: [troubleshooting](docs/troubleshooting.md), then an
[issue](https://github.com/skullbloc/ck3agent/issues/new/choose); the forms ask
for `ck3agent doctor` output. Questions and show-and-tell:
[Discussions](https://github.com/skullbloc/ck3agent/discussions). Security
problems: [SECURITY.md](SECURITY.md), never a public issue.

Contributions are welcome under the DCO: [CONTRIBUTING.md](CONTRIBUTING.md),
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Windows and macOS:
[port plan](docs/adr/0001-windows-macos-port.md). Built on Zydis, RapidJSON,
stb_image and the MCP Python SDK ([THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)).

## Status and license

Alpha, versioned year.series.patch ([CHANGELOG.md](CHANGELOG.md)). Each release supports
one game version and refuses all others. Code [Apache-2.0](LICENSE), docs
[CC BY 4.0](LICENSE-docs), third party [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md),
[SECURITY.md](SECURITY.md), [CITATION.cff](CITATION.cff).

Crusader Kings® and Paradox Interactive® are registered trademarks of Paradox
Interactive AB; Claude is a trademark of Anthropic, PBC. ck3agent is not
affiliated with or endorsed by either. It ships no game assets and no game
code beyond the short byte patterns in `re/offsets/signatures.h` that locate
functions at load and the pieces of script named below; it works by reading and writing the memory of a copy of the
game you own, with offsets found by reverse engineering its Linux and Windows binaries.
The lists of the game's own names, and the short pieces of its script in the
bridge's headers, the tests and the two small mods, remain Paradox
Interactive's and are not under this licence ([NOTICE](NOTICE) names the files). Release 2026.12.12 also carried
the cost blocks of 14 causes of war word for word; since 2026.12.13 the bridge
reads them from your own game files.
Paradox's EULA and Steam's terms are between you and them: single-player
only, never Ironman, achievement or multiplayer games.
