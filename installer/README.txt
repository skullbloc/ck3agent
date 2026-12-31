ck3agent: let Claude play Crusader Kings III (Linux x86_64, single-player).

  1. ./install.sh                  installs the bridge and the ck3agent command, runs setup
                                  CK3 not in a Steam library? ./install.sh --ck3 PATH/binaries/ck3
  2. ck3agent launch --continue    starts CK3 with the bridge and waits for the game
  3. cd ~/ck3agent-play && claude  Claude cannot play your own character: bind an AI ruler

VERSION holds the ck3agent release version. `ck3agent version` prints it with
the one CK3 build it supports; any other build is refused.
If something fails: `ck3agent doctor`, then docs/troubleshooting.md.
Docs, in this directory: docs/getting-started.md; the tools: docs/reference/tools.md;
paths and saves: docs/reference/files-and-paths.md.
policy_mod/ holds the standing-policy mod; install it by hand: docs/standing-policies.md.
proposal_mod/ holds the incoming-proposal mod and its generator; install it by hand: docs/incoming-proposals.md.
Online: https://github.com/skullbloc/ck3agent/blob/main/docs/getting-started.md
