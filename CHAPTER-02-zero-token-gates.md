# Chapter 2. Zero-token gates

## The idea

Most ticks should do nothing. A gate is a few lines of ordinary code that answers one question: "is there anything here that needs a model?" If not, the loop exits, and that tick costs nothing.

This is the single largest cost lever in the kit. A loop that wakes a model every 15 minutes to ask "anything new?" spends tokens on 96 mostly empty runs a day. A loop with gates spends tokens only when something happened.

## What makes a good gate

1. **Deterministic.** Same input, same answer. No model, no randomness.
2. **Cheap.** A file read, an HTTP GET, a regex, a hash comparison. Seconds, not minutes.
3. **Biased toward quiet.** A false negative costs you a late reaction. A false positive costs a model run. Tune the threshold so that a missed event is caught on the next tick rather than firing on noise.
4. **Self-describing.** When it fires, it hands the model the detail it needs (which rows are new, what the answer text was) so the model does not have to rediscover it.
5. **Fail-closed on its own errors, fail-open on yours.** If the queue server is unreachable, the gate prints `QUIET` and writes the error to stderr. It does not fire the model to investigate. A separate health check watches the plumbing.

## The four gate patterns

### 1. Answers waiting

A human answered something in the decision queue. The gate is `dq.py answered`, which prints `ANSWERED n` with one line per unacknowledged answer, or `QUIET`. Chapter 4 covers the queue. This gate uses a stronger model, because acting on a human's answer is a judgment task.

### 2. New rows from a scan

A script fetches a feed, diffs it against a `seen` set and writes only the new rows. It prints `NEW n of m`. The gate fires on `^NEW [1-9]`. The model scores only the new rows. This is the pattern in `templates/flows/scan_example.py`, and it is how a 100-source scan can cost almost nothing on a quiet day.

### 3. Page or feed changed

A change-detection service, or a ten-line script that hashes a page, tells you something changed. The gate compares the stored hash and fires when it differs. Store the baseline when you check, not when the model finishes, otherwise a failed run will re-fire the same change forever.

### 4. Time slots

Some work is simply scheduled: a morning review, an evening batch. `state.schedule` holds times, a kind and a task. Two kinds exist.

1. `claude`: always fires at the slot, because the task needs judgment.
2. `script`: runs a command first and fires only if the output matches `fire_if`. A morning send batch that is entirely mechanical runs with no model at all and wakes one only if it hits a stop condition.

Slots have a grace window. If the laptop was asleep at 08:00 and wakes at 08:40, the slot still fires. If it wakes at 14:00 the slot is marked missed and skipped to the next one. Running a morning task in the afternoon is usually worse than skipping it.

## Anatomy of `gates.py`

Read `templates/gates.py`. It is about 150 lines and has three commands.

1. `check` loads the state, runs every enabled gate command and every due schedule slot, merges new triggers with any pending ones from a failed run, saves, and prints one JSON line. The line holds the trigger list and the strongest model any trigger asked for.
2. `done <rc>` is called by `tick.sh` after the model run. Zero clears pending triggers. Non-zero increments attempts and drops a trigger after three failures.
3. `DRY=1` runs everything read-only. No state written, no scripts run for schedule items. This is how you test a new gate without consuming a real event.

### Config lives in state.json, not code

```json
"gate_commands": [
  {"name": "decision_answers", "run": "python3 ${AGENT_HOME}/decision-queue/dq.py answered --summary",
   "fire_if": "^ANSWERED", "model": "opus", "task": "Act on each answer, then ack it."}
]
```

Adding a gate is a JSON edit. No code change, no redeploy. The model never edits this section (the tick prompt forbids touching `gates`), so you own the definition of "worth waking up for".

## Writing your own gate: a checklist

1. Write the check as a command that prints a one-line verdict on the first line. Start verdicts with a stable keyword (`NEW`, `ANSWERED`, `ERROR`).
2. Run it by hand twice. The first run should fire, the second should be quiet. If the second also fires, your baseline is not being saved.
3. Add it to `gate_commands` with `enabled: false`. Run `DRY=1 python3 gates.py check` and read the stderr line.
4. Enable it. Watch `logs/tick.out` for a day. Count false positives.
5. Pick the model: haiku for mechanical triage, sonnet by default, opus for anything with a human answer or a send decision.

## Common mistakes

1. **A gate that calls a model.** Then it is not a gate. If you need fuzzy matching, use a regex or a keyword score first and model only the survivors.
2. **Baseline updated after the model run.** A crash re-fires forever. Commit baselines at check time.
3. **No dedupe key.** Rows without a stable id are "new" every run. Choose the key (a URL, an id) before you write the scan.
4. **Unbounded detail.** Cap the detail you hand the model (the template caps at 3,000 characters). A trigger with 4,000 rows is a cost bug.
5. **Gates that mutate the world.** A gate may write its own baseline. It must never send, post or delete.
6. **Silent failure.** A gate that errors out and prints nothing looks identical to a quiet day. Print the error to stderr and count it.

## Measuring the savings

Log two numbers per day: ticks run, and model runs started. The ratio is your gate efficiency. In a typical loop that polls every 15 minutes, 96 ticks produce a handful of model runs. Multiply the gap by your average tick cost and you have the dollar figure for your own setup. Write it down once, because it is the number that justifies keeping the machinery.
