ck3agent: let Claude play Crusader Kings III (Windows x86_64, single-player).

  1. Right-click install.ps1 > Run with PowerShell
     (or: powershell -ExecutionPolicy Bypass -File .\install.ps1)
     It installs the ck3agent command, checks your ck3.exe is the supported build,
     places the bridge (msacm32.dll) beside ck3.exe, and writes the play directory
     (.mcp.json, the play protocol CLAUDE.md, .claude\settings.json).
  2. Start Crusader Kings III from Steam and load a save.
  3. cd %USERPROFILE%\ck3agent-play and run claude. Claude cannot play your own
     character: bind an AI ruler.

The tools: the ck3 server serves 13 (observe, inspect, query, discover, cbs,
plan_war, declare_war, do, steer, succession_plan, set_phase, pass_turn,
session); the play protocol, CLAUDE.md in the play directory, says how each is
called. A few calls are missing on Windows; they answer unavailable_on_build or
not_on_windows instead of acting.

Supported build: pin.json names the one ck3.exe this release works with (an
older one can be had in Steam under Properties > Betas, if Steam offers it). On any other build the bridge stays off and the game runs
unmodified. Needs Python 3.11 or newer.

Settings (environment variables, all optional):
  CK3AGENT_GAME_DIR   the Crusader Kings III directory (else found through Steam)
  CK3AGENT_DATA_DIR   where the venv and install.json live (else %LOCALAPPDATA%\ck3agent)
  CK3AGENT_PLAY_DIR   the play directory (else %USERPROFILE%\ck3agent-play)
  CK3_BRIDGE_PORT     the bridge's TCP loopback port (else a free one)
The bridge writes bridge.log and endpoint.json (its port and token, which the
server reads) to %LOCALAPPDATA%\ck3agent, whatever CK3AGENT_DATA_DIR says;
with CK3_INSTANCE_ID set, to %LOCALAPPDATA%\ck3agent\inst\<id>.

Check: %LOCALAPPDATA%\ck3agent\venv\Scripts\ck3agent.exe doctor
Remove: uninstall.ps1 (the msacm32.dll it placed, the command, the bridge's logs and
the ck3 entry of .mcp.json; the rest of the play directory stays).
Guide: https://github.com/skullbloc/ck3agent/blob/main/docs/windows.md
Licence: LICENSE and NOTICE; third-party parts: THIRD_PARTY_LICENSES.md, and each
wheel in wheels\ carries its own. The other paths those pages name are in the source
repository, https://github.com/skullbloc/ck3agent.
