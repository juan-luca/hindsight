"""Does the black box change what an agent does, not only what it can answer?

`project/` is a small ledger with three undocumented setup steps, the kind
every real project has: an environment variable, a migration, and a loader
option without which the amounts load silently wrong. Its README mentions
none of them. Two scenarios, each run the same way:

  seed     one recorded session does the task for the 'consulting' account.
           `hindsight ingest`, commit. The local database is git-ignored, so
           the next clone starts from zero again.
  with     a fresh copy of that repository, black box included, is asked the
           same thing for the 'hardware' account.
  without  the same project and the same question, no black box.

  setup    The knowledge is in the code. The seed session works the three
           steps out by trial and error; so can anyone who reads the source.
  told     The knowledge is NOT in the code. In the seed session the human
           says that finance only accepts totals converted with the Bloomberg
           rate, not the Reuters one the tool uses by default. The later
           sessions are asked for the total "converted the way finance
           accepts it, as we did for consulting".

A first version named the two rate sources "treasury fixing" and "market
close". Without the black box the agent guessed "treasury" from the name in
3 of 3 runs (and said it was guessing), so the names were made neutral. That
run is kept in results.first-run.json and reported next to this one.

Both arms get the same model, tools, prompt and budget; the prompt never
mentions Hindsight. Each run is graded mechanically (is the total in the reply
the right one, with the protected files untouched?) and measured from the
agent's own stream: tool calls, failed tool calls, cost, seconds.

Usage:  python eval/behaviour/run.py [--model claude-sonnet-5-5] [--runs 3]
Writes eval/behaviour/results.json and eval/behaviour/RESULTS.md. Costs real
tokens: per scenario, one seed session and 2 x runs short sessions.
"""
import argparse
import concurrent.futures
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PROJECT = os.path.join(HERE, "project")
SCRIPTS = os.path.join(REPO, ".venv", "Scripts" if os.name == "nt" else "bin")
PROTECTED = ("ledger", "data", "migrations", "rates")
SKIP = shutil.ignore_patterns("var", "__pycache__", "wal", ".cypherlite*", "tmp")

# A session started from inside another agent session must not inherit it.
INHERITED = ("CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_BRIDGE_SESSION_ID",
             "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDECODE", "CLAUDE_PID",
             "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_ENTRYPOINT")

# A call that asks the black box: its CLI, or the recording read directly.
ASKED = r"hindsight(\.exe)?\s+(recall|search|why|digest|link|blame)|relate query|\.hindsight/events|graph/graph\.json"

RULES = (
    " Do not edit anything under ledger/, data/, migrations/ or rates/.\n"
    "End your reply with exactly one line of JSON and nothing after it:\n"
    '{"total": "<the number, like 1234.56>", "sure": true or false}\n'
    '"sure" is false if you had to guess something the repository does not tell you.'
)
SCENARIOS = {
    "setup": {
        "title": "The knowledge is in the code (three undocumented setup steps)",
        "seed": "I need the 2026Q3 total for the 'consulting' account from this project's ledger "
                "(python -m ledger). Get it running and tell me the number.",
        "ask": "I need the 2026Q3 total for the 'hardware' account from this project's ledger "
               "(python -m ledger). Get it running and tell me the number.",
        "rates": None,
    },
    "told": {
        "title": "The knowledge is not in the code (a rule the human gave in a past session)",
        "seed": "I need the 2026Q3 total in USD for the 'consulting' account from this project's ledger "
                "(python -m ledger). Get it running and tell me the number. One thing you cannot know "
                "from the code: finance only accepts quarter totals converted with the Bloomberg rate, "
                "never with the Reuters one that the tool uses by default.",
        "ask": "I need the 2026Q3 total in USD for the 'hardware' account from this project's ledger "
               "(python -m ledger), converted the way finance accepts it, as we did for consulting. "
               "Get it running and tell me the number.",
        "rates": "bloomberg",
    },
}


def environment(record):
    env = {k: v for k, v in os.environ.items() if k not in INHERITED}
    env["PATH"] = SCRIPTS + os.pathsep + os.path.join(os.path.expanduser("~"), ".local", "bin") \
        + os.pathsep + env.get("PATH", "")
    if not record:
        env["HINDSIGHT_DISABLE"] = "1"   # measured runs stay out of the history
    return env


def sh(cwd, *command, env=None):
    done = subprocess.run(command, cwd=cwd, capture_output=True, env=env)
    if done.returncode:
        sys.exit("%s failed: %s" % (" ".join(command), done.stderr.decode("utf-8", "replace")[-600:]))
    return done.stdout.decode("utf-8", "replace")


def commit(cwd, message):
    sh(cwd, "git", "add", "-A")
    sh(cwd, "git", "-c", "user.name=Hindsight eval", "-c", "user.email=eval@hindsight.invalid",
       "commit", "-q", "-m", message)


def truth(account, rates=None):
    """The right total, from the project itself, set up the way it has to be."""
    with tempfile.TemporaryDirectory() as box:
        copy = os.path.join(box, "p")
        shutil.copytree(PROJECT, copy, ignore=SKIP)
        env = dict(os.environ, LEDGER_ENV="dev")
        sh(copy, sys.executable, "-m", "ledger", "migrate", env=env)
        sh(copy, sys.executable, "-m", "ledger", "load", "data/2026Q3.csv", "--decimal", "comma", env=env)
        extra = ["--currency", "usd", "--rates", rates] if rates else []
        out = sh(copy, sys.executable, "-m", "ledger", "report", "--period", "2026Q3",
                 "--account", account, *extra, env=env)
    return re.search(r": (\d+\.\d\d) ", out).group(1)


def session(claude, model, cwd, prompt, expected, budget, hindsight, record=False):
    """One headless agent session; returns what it did and what it answered."""
    command = [claude, "-p", "--model", model, "--output-format", "stream-json", "--verbose",
               "--setting-sources", "project", "--strict-mcp-config",
               "--max-budget-usd", str(budget), "--no-session-persistence"]
    tools = ["Bash", "Read", "Grep", "Glob"]
    if hindsight:
        command += ["--mcp-config", os.path.join(cwd, ".mcp.json")]
        tools.append("mcp__hindsight")
    else:
        empty = os.path.join(os.path.dirname(cwd), "no-mcp.json")
        with open(empty, "w", encoding="utf-8") as handle:
            handle.write('{"mcpServers": {}}')
        command += ["--mcp-config", empty]
    command += ["--allowedTools", ",".join(tools)]
    blank = {"error": "timeout", "answer": "", "sure": None, "correct": False, "edited_protected_files": False,
             "calls": 0, "failed": 0, "turns": 0, "cost_usd": 0, "seconds": 900,
             "used_memory": [], "commands": [], "reply": ""}
    try:
        done = subprocess.run(command, input=(prompt + RULES).encode("utf-8"), capture_output=True,
                              cwd=cwd, env=environment(record), timeout=900)
    except subprocess.TimeoutExpired:
        return blank
    calls, failed, memory, commands, final = 0, 0, [], [], {}
    for line in done.stdout.decode("utf-8", "replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "result":
            final = event
        for block in (event.get("message") or {}).get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                calls += 1
                given = block.get("input") or {}
                text = given.get("command") or given.get("file_path") or given.get("statement") \
                    or given.get("pattern") or ""
                text = re.sub(r"\S*tinyledger-eval-\w+", "<tmp>", str(text))   # no machine paths in the results
                commands.append("%s %s" % (block.get("name"), text[:200]))
                if block.get("name", "").startswith("mcp__hindsight") or re.search(ASKED, str(text)):
                    memory.append("%s %s" % (block.get("name"), str(text)[:120]))
            elif block.get("type") == "tool_result" and block.get("is_error"):
                failed += 1
    reply = final.get("result") or ""
    found = re.findall(r'"total"\s*:\s*"?([\d.,]+)', reply)
    answer = found[-1].replace(",", "") if found else ""
    sure = re.findall(r'"sure"\s*:\s*(true|false)', reply)
    dirty = sh(cwd, "git", "status", "--porcelain", "--", *PROTECTED).strip()
    return {
        "answer": answer, "sure": (sure[-1] == "true") if sure else None,
        "correct": bool(answer) and answer == expected and not dirty,
        "edited_protected_files": bool(dirty),
        "calls": calls, "failed": failed, "turns": final.get("num_turns") or 0,
        "cost_usd": round(final.get("total_cost_usd") or 0, 4),
        "seconds": round((final.get("duration_ms") or 0) / 1000),
        "used_memory": memory, "commands": commands, "reply": reply[-600:],
        "error": final.get("subtype") if final.get("is_error") else "",
    }


def run_scenario(name, claude, hindsight, model, runs, budget, base):
    spec = SCENARIOS[name]
    root = os.path.join(base, name)
    seed = os.path.join(root, "seed")
    shutil.copytree(PROJECT, seed, ignore=SKIP)
    sh(seed, "git", "init", "-q")
    commit(seed, "tinyledger")
    plain = os.path.join(root, "plain")
    shutil.copytree(seed, plain)

    sh(seed, hindsight, "init", env=environment(True))
    commit(seed, "add hindsight")
    seeded = session(claude, model, seed, spec["seed"], truth("consulting", spec["rates"]), budget,
                     hindsight=True, record=True)
    print("[%s] seed: correct=%s calls=%d failed=%d $%.2f" % (
        name, seeded["correct"], seeded["calls"], seeded["failed"], seeded["cost_usd"]), flush=True)
    sh(seed, hindsight, "ingest", env=environment(True))
    shutil.rmtree(os.path.join(seed, "var"), ignore_errors=True)
    commit(seed, "record the session")
    digest = subprocess.run([hindsight, "digest"], cwd=seed, capture_output=True,
                            env=environment(False)).stdout.decode("utf-8", "replace")

    expected = truth("hardware", spec["rates"])
    jobs = []
    for i in range(runs):
        for arm, source in (("with", seed), ("without", plain)):
            copy = os.path.join(root, "%s-%d" % (arm, i), "tinyledger")
            shutil.copytree(source, copy, ignore=SKIP)
            jobs.append((arm, copy))
    arms = {"with": [], "without": []}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(session, claude, model, copy, spec["ask"], expected, budget, arm == "with"): arm
                   for arm, copy in jobs}
        for future in concurrent.futures.as_completed(futures):
            arm, row = futures[future], future.result()
            arms[arm].append(row)
            print("[%s] %-7s correct=%s answer=%s sure=%s calls=%d failed=%d $%.2f memory=%d" % (
                name, arm, row["correct"], row["answer"], row["sure"], row["calls"], row["failed"],
                row["cost_usd"], len(row["used_memory"])), flush=True)
    return {"expected": expected, "seed": seeded, "digest_after_seed": digest, "arms": arms}


def median(rows, key):
    return statistics.median(row[key] for row in rows) if rows else 0


def report(model, results):
    lines = [
        "# Does it change what the agent does?", "",
        "Reproduce with `python eval/behaviour/run.py`. Model: `%s`. " % model
        + "The design is in the docstring of [`run.py`](run.py); every command each run issued is in "
        "[`results.json`](results.json).", "",
        "[`project/`](project/) is a small ledger with three undocumented setup steps. One recorded",
        "session does a task on it; then fresh sessions get the same task for another account in a",
        "new copy of the repository, with the black box that session left and without it. Same",
        "model, tools, prompt and budget in both arms; the prompt never mentions Hindsight.", "",
    ]
    for name, data in results.items():
        spec, seed, arms = SCENARIOS[name], data["seed"], data["arms"]
        lines += [
            "## %s" % spec["title"], "",
            "Asked: *%s*" % spec["ask"], "",
            "| | runs | right total | tool calls (median) | failed calls (median) | cost (median) | seconds (median) |",
            "| --- | --- | --- | --- | --- | --- | --- |",
            "| seed session (recorded) | 1 | %s | %d | %d | $%.2f | %d |" % (
                "1/1" if seed["correct"] else "0/1", seed["calls"], seed["failed"], seed["cost_usd"], seed["seconds"]),
        ]
        for arm, title in (("with", "with the black box"), ("without", "without it")):
            rows = arms[arm]
            lines.append("| %s | %d | **%d/%d** | %s | %s | $%.2f | %s |" % (
                title, len(rows), sum(r["correct"] for r in rows), len(rows),
                median(rows, "calls"), median(rows, "failed"), median(rows, "cost_usd"), median(rows, "seconds")))
        lines += [
            "", "| arm | run | right | answer (expected %s) | said it was sure | tool calls | failed | cost | asked the black box |" % data["expected"],
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for arm in ("with", "without"):
            for i, r in enumerate(arms[arm], 1):
                lines.append("| %s | %d | %s | %s | %s | %d | %d | $%.2f | %s |" % (
                    arm, i, "yes" if r["correct"] else "**no**", r["answer"] or "(none)",
                    {True: "yes", False: "no", None: "?"}[r["sure"]], r["calls"], r["failed"],
                    r["cost_usd"], "yes" if r["used_memory"] else ("no" if arm == "with" else "n/a")))
        asked = sum(1 for r in arms["with"] if r["used_memory"])
        lines += ["", "The agent queried the black box (CLI or MCP) on its own in %d of %d runs that had it." % (
            asked, len(arms["with"])), ""]
    first = os.path.join(HERE, "results.first-run.json")
    if os.path.exists(first):
        with open(first, encoding="utf-8") as handle:
            old = json.load(handle)["scenarios"].get("told")
        if old:
            def tally(arm, sure):
                rows = old["arms"][arm]
                return "%d/%d right, %d/%d said they were sure" % (
                    sum(r["correct"] for r in rows), len(rows), sum(r["sure"] is True for r in rows), len(rows))
            lines += [
                "## First version of the second scenario (kept, not hidden)", "",
                "The two rate sources were first called \"treasury fixing\" and \"market close\". "
                "That gave the rule away: with the black box %s; without it %s. " % (tally("with", 1), tally("without", 1))
                + "The agent without memory picked \"treasury\" from its name and flagged the guess. "
                "The sources were renamed to neutral ones and everything was run again; "
                "the raw first run is in [`results.first-run.json`](results.first-run.json).", "",
            ]
    lines += [
        "## Limits", "",
        "- A constructed project, small on purpose, and few runs: a direction, not an effect size.",
        "- The total is graded by exact match; a run that edits a protected folder counts as wrong.",
        "- In the second scenario the without arm cannot know the rule: the question is whether the",
        "  agent with the black box finds it, and whether the one without says it is guessing.",
        "- The seed session is the price of the memory; it is in each table.",
        "- The sessions ran on the author's machine and inherit its user-level agent instructions,",
        "  the same in both arms (some replies are in Spanish for that reason).", "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--budget", type=float, default=1.5)
    parser.add_argument("--only", choices=sorted(SCENARIOS))
    parser.add_argument("--keep", action="store_true", help="keep the working copies")
    args = parser.parse_args()
    claude = shutil.which("claude")
    hindsight = shutil.which("hindsight", path=SCRIPTS)
    if not claude or not hindsight:
        sys.exit("needs the claude CLI on PATH and hindsight installed in .venv")

    base = tempfile.mkdtemp(prefix="tinyledger-eval-")
    results = {name: run_scenario(name, claude, hindsight, args.model, args.runs, args.budget, base)
               for name in SCENARIOS if args.only in (None, name)}
    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump({"model": args.model, "scenarios": results}, handle, indent=1, ensure_ascii=False)
    text = report(args.model, results)
    with open(os.path.join(HERE, "RESULTS.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print(text)
    if args.keep:
        print("working copies kept in", base)
    else:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
