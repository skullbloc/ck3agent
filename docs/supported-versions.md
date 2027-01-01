# Your game updated: what now?

Each ck3agent release supports exactly one CK3 build. After a Steam update,
the bridge refuses to load until a matching release exists. The game itself
still runs normally.

| ck3agent | CK3 build | BuildID |
|----------|-----------|---------|
| 2026.12.13 | 1.21.2, Linux native (Steam) | `0dee306cd340e4443c66678adf93fdeb801f51d7` |
| 2026.12.13 | 1.21.2, Windows (Steam) | CodeView `28afd73c2782420191916cf98d5fda6c00000001` |
| 2026.12.12 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.11 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.10 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.9 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.8 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.7 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.6 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.5 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.4 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.3 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.2 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.1 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.12.0 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.11.0 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |
| 2026.10.0 | 1.18.3.1, Linux native (Steam) | `e61ff2642f07094defd140fcc98e078d42541275` |

Why: the bridge reads game memory at addresses found by reverse engineering
one binary. On another binary those addresses are wrong, which gives wrong
answers or a crash.

## Prerequisites

- Steam with CK3 installed.

## Steps

1. **Back up your saves** before any version change. They are in
   `~/.local/share/Paradox Interactive/Crusader Kings III/save games/`, on
   Windows in `Documents\Paradox Interactive\Crusader Kings III\save games`.
2. **If your game is older,** update it in Steam, or stay on ck3agent
   2026.12.12, which is for 1.18.3.1 on Linux. **If it is newer,** right-click Crusader
   Kings III in Steam, Properties, Betas, and choose the branch named after
   1.21.2 if one is offered.
3. **Stop further updates.** Properties, Updates, Automatic updates: "Only
   update this game when I launch it". On Linux `ck3agent launch` starts the
   binary directly, not through Steam's Play button. On Windows you start the
   game from Steam, which then updates it: this setting does not hold a version
   there.
4. **Watch for a matching release.** On GitHub: Watch, Custom, Releases on
   [skullbloc/ck3agent](https://github.com/skullbloc/ck3agent).

### Running anyway (unsupported, Linux only)

```bash
ck3agent launch --continue --allow-unsupported-build
```

Some reads work, others return wrong values, and the game may crash or write
a corrupted save. Back up the save first. Do not report bugs from these runs.

## Check it worked

`ck3agent doctor` reports the CK3 build as supported.

## If it fails

- No 1.21.2 branch under Betas: wait for a new release, or on Linux run unsupported.
- The bridge log shows `REFUSED: unsupported CK3 build` and the BuildID it
  found. Include those lines in any issue about a new game version.
