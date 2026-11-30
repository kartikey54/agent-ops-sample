#!/usr/bin/env python3
"""Zero-token gates for tick.sh. Python stdlib only.

  gates.py check       run every gate; print one JSON line {"triggers": [...], "model": ...}
  gates.py done <rc>   after the model run: rc 0 clears pending triggers, else keep for retry

A gate is cheap, deterministic code. It decides whether a model run is worth paying for.
Gate kinds (all configured in state.json, nothing is hard-coded here):
  gate_commands  run a shell command, fire when its output matches the regex fire_if
  schedule       time slots; kind "claude" always fires, kind "script" runs a command first
Fired triggers persist in gates.pending_triggers until a model run succeeds.
After MAX_ATTEMPTS failed runs a trigger is dropped and a note is written to state.notes.
Set DRY=1 to run without writing state or running schedule scripts.
"""
import datetime as dt, json, os, re, subprocess, sys

HOME = os.environ.get("AGENT_HOME") or os.path.dirname(os.path.abspath(__file__))
STATE = os.environ.get("TICK_STATE") or os.path.join(HOME, "state.json")
DRY = os.environ.get("DRY") == "1"
GRACE_MIN = 120      # a missed slot still fires up to 2 h late (laptop asleep), never later
MAX_ATTEMPTS = 3
now = dt.datetime.now()


def note(*a):
    print(*a, file=sys.stderr, flush=True)


def load():
    with open(STATE) as f:
        return json.load(f)


def save(s):
    if DRY:
        return
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=1)
    os.replace(tmp, STATE)      # atomic: a crash never leaves half a state file


def run_cmd(cmd, timeout=300):
    cmd = os.path.expandvars(cmd)
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return "TIMEOUT"


def gate_commands(s, trig):
    for g in s.get("gate_commands", []):
        if not g.get("enabled", True):
            continue
        out = run_cmd(g["run"])
        hit = bool(re.search(g["fire_if"], out, re.M))
        note(f"gate {g['name']}: {'FIRED' if hit else 'quiet'} | {out.splitlines()[0][:100] if out else '(no output)'}")
        if hit:
            trig.append({"type": "gate", "name": g["name"], "model": g.get("model", "sonnet"),
                         "task": g.get("task", ""), "detail": out[-3000:]})


def due_slot(item):
    last = dt.datetime.fromisoformat(item["last_run"]) if item.get("last_run") else None
    for t in sorted(item.get("times", []), reverse=True):
        h, m = map(int, t.split(":"))
        slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if slot <= now:
            if last is None or last < slot:
                return slot if (now - slot).total_seconds() <= GRACE_MIN * 60 else "missed"
            return None
    return None


def gate_schedule(s, trig):
    for name, item in s.get("schedule", {}).items():
        if not item.get("enabled", True):
            continue
        slot = due_slot(item)
        if slot is None:
            continue
        stamp = now.isoformat(timespec="seconds")
        if slot == "missed":
            note(f"schedule {name}: slot missed by more than {GRACE_MIN} min, skipped")
            item["last_run"] = stamp
            continue
        if item["kind"] == "claude":
            trig.append({"type": "schedule", "name": name, "model": item.get("model", "sonnet"), "task": item["task"]})
            item["last_run"] = stamp
            continue
        if DRY:
            note(f"schedule {name}: due, DRY, would run: {item['run']}")
            continue
        out = run_cmd(item["run"], timeout=3 * 3600)
        item["last_run"] = stamp
        item["last_output_tail"] = out[-600:]
        if item.get("fire_if") and re.search(item["fire_if"], out, re.M):
            trig.append({"type": "schedule", "name": name, "model": item.get("model", "sonnet"),
                         "task": item["task"], "detail": out[-1500:]})
        else:
            note(f"schedule {name}: ran, no model needed")


def check():
    s = load()
    s["last_tick"] = now.isoformat(timespec="seconds")
    s["counters"]["ticks"] = s["counters"].get("ticks", 0) + 1
    trig = []
    gate_commands(s, trig)
    gate_schedule(s, trig)
    pending = s["gates"].get("pending_triggers", [])
    if pending:
        note(f"carried over {len(pending)} trigger(s) from a failed run")
    for t in trig:
        t["fired_at"] = s["last_tick"]
        t["attempts"] = 0
    allt = pending + trig
    s["gates"]["pending_triggers"] = allt
    s["counters"]["gates_fired"] = s["counters"].get("gates_fired", 0) + len(trig)
    save(s)
    order = {"haiku": 0, "sonnet": 1, "opus": 2, "fable": 3}
    model = max((t.get("model", "sonnet") for t in allt), key=lambda m: order.get(m, 1), default="sonnet")
    print(json.dumps({"triggers": allt, "model": model, "dry": DRY}))


def done(rc):
    s = load()
    s["last_claude_run"] = now.isoformat(timespec="seconds")
    s["counters"]["claude_runs"] = s["counters"].get("claude_runs", 0) + 1
    if rc == 0:
        s["gates"]["pending_triggers"] = []
    else:
        s["counters"]["claude_failures"] = s["counters"].get("claude_failures", 0) + 1
        keep = []
        for t in s["gates"].get("pending_triggers", []):
            t["attempts"] = t.get("attempts", 0) + 1
            if t["attempts"] < MAX_ATTEMPTS:
                keep.append(t)
            else:
                s.setdefault("notes", []).append(f"{s['last_claude_run']} dropped trigger after {MAX_ATTEMPTS} failed runs: {json.dumps(t)[:300]}")
        s["gates"]["pending_triggers"] = keep
    save(s)


if __name__ == "__main__":
    if sys.argv[1:2] == ["check"]:
        check()
    elif sys.argv[1:2] == ["done"] and len(sys.argv) > 2:
        done(int(sys.argv[2]))
    else:
        sys.exit(__doc__)
