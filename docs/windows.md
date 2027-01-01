# On Windows

ck3agent runs on 64-bit Windows 10 and 11 with the Steam version of Crusader
Kings III **1.21.2**. It is new in 2026.12.13 and was tried on one Windows 11
computer, always with Steam closed: the game then starts without its expansions.
A game started from a signed-in Steam, with expansions, has not been tried.

## You need

- Crusader Kings III 1.21.2 from Steam, started once.
- Python 3.11 or newer from [python.org](https://www.python.org/downloads/windows/), with "Add to PATH" ticked.
- [Claude Code](https://docs.claude.com/en/docs/claude-code), signed in.
- A single-player save that is not Ironman.

## Install

1. Download `ck3agent-2026.12.13-windows-x86_64.zip` and
   `SHA256SUMS-windows` from the
   [releases page](https://github.com/skullbloc/ck3agent/releases). To check the
   zip, compare the two:

   ```powershell
   Get-FileHash .\ck3agent-2026.12.13-windows-x86_64.zip
   Get-Content .\SHA256SUMS-windows
   ```

2. Close the game and unpack the zip. In the unpacked folder run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```

   It installs the `ck3agent` command in a folder of its own, checks that your
   game is the supported version, puts the bridge (`msacm32.dll`) beside
   `ck3.exe` and writes the play directory.
3. Start the game from Steam and load a save.
4. `cd $env:USERPROFILE\ck3agent-play` and run `claude`. Claude cannot play
   your own character: it takes a ruler the computer plays.

The game runs in your own CK3 folder (`Documents\Paradox Interactive\Crusader
Kings III`): what is saved while Claude plays, autosaves too, lies among your own
saves. Keep a copy of a save you care about.

`msacm32.dll` is not signed. Windows may warn about it, and an antivirus may
question a library beside a game; it is the ck3agent bridge, and the game does
not need it. The zip is built on the maintainer's computer from this
repository's source, not by the release workflow, so there is no build attestation for it.

## What is missing on Windows

These answer `unavailable_on_build` or `not_on_windows` and do nothing:

- orders to armies (move, disband, raid), and holding an army in place;
- the parts of an opinion, the reasons for an imprisonment, distances between
  provinces, innovation and fascination progress.

What the changelog names as missing on 1.21.2 is missing here too.

The game judges a decision by its AI's rule there, so some decisions a player
may take are refused.

Some answers say less than on Linux, and say so: why a decision is refused, for
one. `ck3agent launch` is for
Linux; on Windows start the game from Steam.

## Remove it

Run `uninstall.ps1` from the same folder. It removes the bridge and its
logs, the `ck3agent` command and the `ck3` entry of `.mcp.json`. The rest of
the play directory, `CLAUDE.md` and `.claude` among it, stays; delete it by hand.
If you installed with `CK3AGENT_DATA_DIR` set, set it to the same folder first.
Until you run it, the game loads the bridge at every start.

## If it does not work

- `%LOCALAPPDATA%\ck3agent\venv\Scripts\ck3agent.exe doctor` checks the game,
  the library and whether the bridge answers.
- `%LOCALAPPDATA%\ck3agent\game-files` (105 MB) holds copies of the game's
  script files, so that the first answers do not wait for thousands of files.
  It can be deleted at any time; `CK3_AGENT_GAME_FILES=off` does without it.
- The bridge writes `%LOCALAPPDATA%\ck3agent\bridge.log`. `REFUSED: unsupported
  CK3 build` there means that the game is another version: see
  [your game updated](supported-versions.md).
- No log at all: `msacm32.dll` is not beside `ck3.exe`, or an antivirus removed
  it.
