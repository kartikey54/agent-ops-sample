# Agent Ops sample

A free sample of the Agent Ops kit: the zero-token gate pattern for running Claude Code agents on a schedule without paying for idle ticks.

## What is here

1. `gates.py`: runs cheap checks every tick and starts a model only when a gate fires. Python stdlib only.
2. `state.json`: the one file that survives between fresh-context ticks.
3. `TICK_PROMPT.md`: the short prompt a fresh tick receives.
4. `browser-lock.sh`: a single-owner lock for a shared browser session.
5. `CHAPTER-02-zero-token-gates.md`: the chapter explaining why and how.

## Quickstart

```bash
git clone <this repo> && cd agent-ops-sample
export AGENT_HOME="$PWD"
DRY=1 python3 gates.py check          # quiet: prints {"triggers": [], ...}, spends no tokens
mkdir inbox && touch inbox/example.txt
DRY=1 python3 gates.py check          # the inbox_files gate fires
./browser-lock.sh acquire demo 0 && ./browser-lock.sh status && ./browser-lock.sh release
```

Edit `gate_commands` in `state.json` to add your own gates. Replace `YOUR_CONTACT_PLACEHOLDER` with your own values.

## License

MIT, see `LICENSE`.
