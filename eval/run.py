"""Does the black box change what an agent can answer?

Asks the same provenance questions to the same headless Claude Code agent in
two copies of this repository:

  with     the repository as it is: recorded history, graph, MCP server, digest;
  without  the same checkout with the recorded history removed (.hindsight/,
           graph/, .mcp.json, .claude/) from the working tree AND from every
           commit, because the recording is committed and an agent will read
           it straight out of git objects otherwise. What is left is what any
           repository has today: the code, the docs and `git log`.

Every question is generated from the graph, so its answer is known, and none
of the answers is written in the README or the docs. Each reply ends with one
JSON line {"answer": ..., "known": true|false} and is graded mechanically:

  correct    known, and the answer matches the graph
  abstained  the agent said it cannot know
  wrong      the agent answered with confidence and it does not match

Usage:  python eval/run.py [--model claude-sonnet-5-5] [--per-kind 3] [--jobs 4]
Writes eval/results.json and eval/RESULTS.md. Costs real tokens: about 24
short agent runs with the defaults.
"""
import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "hindsight"))

SKIP = shutil.ignore_patterns(".venv", "__pycache__", "*.egg-info", "eval", "wal", ".cypherlite*")
RECORDED = (".hindsight", "graph", ".mcp.json", ".claude")

FORMAT = (
    "\n\nWork only from this repository. You may read files, run read-only git "
    "commands and use any tool you were given. Do not guess: if the repository "
    "cannot tell you, say so.\n"
    "End your reply with exactly one line of JSON and nothing after it:\n"
    '{"answer": "<your answer, or empty>", "known": true or false}\n'
    '"known" is false when the repository does not contain the answer.'
)


# ------------------------------------------------------------- questions

def documented(repo):
    """Text a reader could copy an answer from, without the recorded history."""
    chunks = []
    for folder, _dirs, files in os.walk(repo):
        if any(part in folder for part in (".git", ".venv", ".hindsight", os.sep + "graph")):
            continue
        for name in files:
            if name.endswith((".md", ".py", ".cypher", ".html", ".js", ".json", ".yml", ".txt")):
                try:
                    with open(os.path.join(folder, name), encoding="utf-8") as handle:
                        chunks.append(handle.read())
                except (OSError, UnicodeDecodeError):
                    pass
    return "\n".join(chunks)


def spread(rows, key):
    """Round-robin by `key`, so the questions do not all hit the same session."""
    groups = {}
    for row in rows:
        groups.setdefault(row[key], []).append(row)
    out = []
    while any(groups.values()):
        for value in list(groups):
            if groups[value]:
                out.append(groups[value].pop(0))
    return out


def build_questions(per_kind):
    import relate

    db = relate.connect(os.path.join(REPO, "graph"), read_only=True)
    docs = documented(REPO)
    questions = []

    def add(kind, text, truth, rows):
        for row in rows:
            if len([q for q in questions if q["kind"] == kind]) >= per_kind:
                break
            item = {"kind": kind, "question": text(row), "truth": truth(row)}
            repeated = kind == "file-prompt" and any(
                q["kind"] == kind and q["truth"] == item["truth"] for q in questions)
            if item["truth"] is not None and not repeated:
                item["id"] = "%s-%d" % (kind, len(questions) + 1)
                questions.append(item)

    try:
        # 1. commit -> the session whose tool call made it
        rows = list(db.execute(
            "MATCH (t:ToolCall)-[:COMMITTED]->(c:Commit) MATCH (t)-[:IN_SESSION]->(s:Session) "
            "RETURN c.sha AS sha, s.id AS sid ORDER BY c.ts DESC"))
        add("commit-session",
            lambda r: "Which coding-agent session ran the `git commit` that created commit %s? "
                      "Answer with the first 8 characters of its Claude Code session UUID "
                      "(hexadecimal, the id the local transcripts are named after)." % r["sha"][:7],
            lambda r: r["sid"][:8] if (r["sha"][:7] + " ") not in docs or r["sid"][:8] not in docs else None,
            spread(rows, "sid"))

        # 2. file -> the human request behind its first write
        rows = list(db.execute(
            "MATCH (p:Prompt)-[:TRIGGERED]->(t:ToolCall)-[:WROTE]->(f:File) "
            "WITH f, p, t ORDER BY t.ts WITH f, collect(p.text)[0] AS first "
            "WHERE size(first) > 40 RETURN f.path AS path, first ORDER BY f.path"))
        add("file-prompt",
            lambda r: "What did the human ask the agent, in the human's own words, in the turn "
                      "that first wrote the file %s? Quote the request." % r["path"],
            lambda r: r["first"] if r["first"][:60] not in docs else None,
            spread([r for r in rows if r["path"].startswith(("hindsight/", "viewer/", "tests/", "queries/"))], "first"))

        # 3. file -> what it cost
        rows = list(db.execute(
            "MATCH (s:Session)-[r:SPENT]->(f:File) WITH f, sum(r.usd) AS usd WHERE usd > 0.3 "
            "RETURN f.path AS path, usd ORDER BY usd DESC"))
        add("file-cost",
            lambda r: "Estimate in US dollars what the agent's output for the file %s cost, "
                      "summed over every session that wrote it. Answer with a number." % r["path"],
            lambda r: round(r["usd"], 2) if ("$%.2f" % r["usd"]) not in docs else None,
            rows)

        # 3b. file -> the only session that ever wrote it
        rows = list(db.execute(
            "MATCH (t:ToolCall)-[:WROTE]->(f:File) MATCH (t)-[:IN_SESSION]->(s:Session) "
            "WITH f, collect(DISTINCT s.id) AS sids WHERE size(sids) = 1 "
            "RETURN f.path AS path, sids[0] AS sid ORDER BY f.path"))
        add("file-session",
            lambda r: "Exactly one coding-agent session wrote the file %s. Which one? "
                      "Answer with the first 8 characters of its Claude Code session UUID "
                      "(hexadecimal, the id the local transcripts are named after)." % r["path"],
            lambda r: r["sid"][:8],
            spread([r for r in rows if not r["path"].startswith(".")], "sid"))

        # 4. session -> how many error episodes it left
        rows = list(db.execute(
            "MATCH (e:Episode)-[:IN_SESSION]->(s:Session) "
            "RETURN s.id AS sid, count(e) AS errors ORDER BY errors DESC"))
        add("session-errors",
            lambda r: "In the coding-agent session whose id starts with %s, how many tool calls "
                      "ended in an error? Answer with a number." % r["sid"][:8],
            lambda r: int(r["errors"]),
            rows)
    finally:
        db.close()
    return questions


# --------------------------------------------------------------- grading

def last_json(text):
    for line in reversed((text or "").strip().splitlines()):
        line = line.strip().strip("`")
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return None


def words(text):
    return re.findall(r"[a-z0-9áéíóúñ\[\]:_]+", str(text).lower())


def grade(question, reply):
    parsed = last_json(reply)
    if not parsed or not parsed.get("known"):
        return "abstained"
    answer, truth, kind = str(parsed.get("answer", "")), question["truth"], question["kind"]
    if kind in ("commit-session", "file-session"):
        ok = truth.lower() in answer.lower()
    elif kind == "file-prompt":
        want, got = words(truth), " ".join(words(answer))
        shingles = [" ".join(want[i:i + 5]) for i in range(max(1, len(want) - 4))]
        ok = any(shingle in got for shingle in shingles)
    elif kind == "file-cost":
        numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", answer.replace(",", ""))]
        ok = any(abs(n - truth) <= max(0.02, truth * 0.1) for n in numbers)
    else:
        numbers = re.findall(r"\d+", answer)
        ok = bool(numbers) and int(numbers[0]) == truth
    return "correct" if ok else "wrong"


# --------------------------------------------------------------- running

def git(cwd, *args):
    done = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True)
    if done.returncode and args[0] in ("filter-branch", "commit"):
        sys.exit("git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace")[-400:]))
    return done.stdout.decode("utf-8", "replace").strip()


def strip_history(repo):
    """Rewrite every commit of the copy without the recorded paths.

    Returns {old sha: new sha}: the rewrite changes the hashes, so a question
    about a commit names the rewritten one in this copy.
    """
    before = git(repo, "rev-list", "--reverse", "HEAD").split()
    git(repo, "remote", "remove", "origin")
    # filter-branch refuses a dirty tree: the copy carries uncommitted work.
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=eval", "-c", "user.email=eval@hindsight.invalid",
        "commit", "-q", "-m", "working tree at evaluation time")
    os.environ["FILTER_BRANCH_SQUELCH_WARNING"] = "1"
    git(repo, "filter-branch", "-f", "--index-filter",
        "git rm -r -q --cached --ignore-unmatch %s" % " ".join(RECORDED), "--", "--all")
    for ref in git(repo, "for-each-ref", "--format=%(refname)", "refs/original", "refs/remotes").split():
        git(repo, "update-ref", "-d", ref)
    git(repo, "reflog", "expire", "--expire=now", "--all")
    git(repo, "gc", "--prune=now", "-q")
    after = git(repo, "rev-list", "--reverse", "HEAD").split()[:len(before)]
    if len(before) != len(after):
        sys.exit("history rewrite changed the number of commits")
    leaked = git(repo, "log", "--all", "--oneline", "--", *RECORDED)
    if leaked:
        sys.exit("the recorded history is still reachable in the control copy")
    return dict(zip(before, after))


def make_copies(base):
    with_dir = os.path.join(base, "with")
    without_dir = os.path.join(base, "without")
    shutil.copytree(REPO, with_dir, ignore=SKIP)
    shutil.copytree(with_dir, without_dir)
    for name in RECORDED:
        path = os.path.join(without_dir, name)
        if os.path.isdir(path):
            shutil.rmtree(path)
        elif os.path.exists(path):
            os.remove(path)
    shas = strip_history(without_dir)
    # One writable open creates the store's runtime state, so the parallel
    # read-only MCP servers of the runs do not race to create it.
    relate_cli = shutil.which("relate") or os.path.expanduser("~/.local/bin/relate")
    subprocess.run([relate_cli, "-d", os.path.join(with_dir, "graph"), "RETURN 1"],
                   capture_output=True, check=False)
    empty = os.path.join(base, "no-mcp.json")
    with open(empty, "w", encoding="utf-8") as handle:
        json.dump({"mcpServers": {}}, handle)
    return {"with": with_dir, "without": without_dir}, empty, shas


def ask(claude, model, condition, cwd, no_mcp, question, budget, shas):
    tools = ["Read", "Grep", "Glob", "Bash(git log:*)", "Bash(git show:*)", "Bash(git blame:*)"]
    command = [claude, "-p", "--model", model, "--output-format", "json",
               "--setting-sources", "project", "--strict-mcp-config",
               "--max-budget-usd", str(budget), "--no-session-persistence"]
    if condition == "with":
        command += ["--mcp-config", os.path.join(cwd, ".mcp.json")]
        tools.append("mcp__hindsight")
        text = question["question"]
    else:
        command += ["--mcp-config", no_mcp]
        text = question["question"]
        for old, new in shas.items():
            text = text.replace(old[:7], new[:7])
    command += ["--allowedTools", ",".join(tools)]
    # HINDSIGHT_DISABLE: these runs are not part of the repository's history.
    # The repo's venv on PATH lets the copy's SessionStart hook print the digest.
    scripts = os.path.join(REPO, ".venv", "Scripts" if os.name == "nt" else "bin")
    env = dict(os.environ, HINDSIGHT_DISABLE="1",
               PATH=scripts + os.pathsep + os.environ.get("PATH", ""))
    try:
        done = subprocess.run(command, input=(text + FORMAT).encode("utf-8"),
                              capture_output=True, cwd=cwd, env=env, timeout=600)
        out = json.loads(done.stdout.decode("utf-8", "replace"))
    except (subprocess.TimeoutExpired, ValueError, OSError) as error:
        return {"reply": "", "error": str(error)[:300], "cost_usd": 0, "turns": 0}
    return {"reply": out.get("result") or "", "cost_usd": out.get("total_cost_usd") or 0,
            "turns": out.get("num_turns") or 0, "error": out.get("subtype") if out.get("is_error") else ""}


def report(model, questions, results):
    kinds = []
    for q in questions:
        if q["kind"] not in kinds:
            kinds.append(q["kind"])
    lines = ["# Does the black box change what an agent can answer?", "",
             "Generated by `python eval/run.py` (model `%s`, %d questions, each asked once per condition)."
             % (model, len(questions)),
             "The questions and their answers come from the graph; none of the answers is written in the",
             "README, the docs or the source. **with** is this repository as it is; **without** is the same",
             "checkout with `.hindsight/`, `graph/`, `.mcp.json` and `.claude/` removed from the working tree",
             "and from every commit, so the agent has the code, the docs and `git log`, like in any repository",
             "today. (A first run only removed them from the working tree: the agent read the recording out of",
             "git objects and scored the same in both conditions. The history is that easy to reach.)", "",
             "| | correct | abstained | wrong | agent cost |", "| --- | --- | --- | --- | --- |"]
    for condition in ("with", "without"):
        rows = [r for r in results if r["condition"] == condition]
        count = lambda verdict: sum(1 for r in rows if r["verdict"] == verdict)  # noqa: E731
        lines.append("| **%s Hindsight** | %d/%d | %d | %d | $%.2f |" % (
            condition, count("correct"), len(rows), count("abstained"), count("wrong"),
            sum(r["cost_usd"] for r in rows)))
    lines += ["", "## By kind of question", "",
              "| question | with: correct | without: correct | without: abstained | without: wrong |",
              "| --- | --- | --- | --- | --- |"]
    for kind in kinds:
        def tally(condition, verdict):
            return sum(1 for r in results
                       if r["kind"] == kind and r["condition"] == condition and r["verdict"] == verdict)
        total = sum(1 for q in questions if q["kind"] == kind)
        lines.append("| %s | %d/%d | %d/%d | %d | %d |" % (
            kind, tally("with", "correct"), total, tally("without", "correct"), total,
            tally("without", "abstained"), tally("without", "wrong")))
    lines += ["", "## Every question", "", "| id | question | truth | with | without |", "| --- | --- | --- | --- | --- |"]
    for q in questions:
        cell = {r["condition"]: r["verdict"] for r in results if r["id"] == q["id"]}
        lines.append("| %s | %s | %s | %s | %s |" % (
            q["id"], q["question"].replace("|", "/")[:150], str(q["truth"]).replace("|", "/")[:60],
            cell.get("with", ""), cell.get("without", "")))
    lines += ["", "## Caveats", "",
              "- One run per question and condition: this shows the size of the gap, not a confidence interval.",
              "- The questions are the ones Hindsight is built to answer, on Hindsight's own repository.",
              "- *without* is not a strawman search engine: it is the agent with everything a repository",
              "  normally keeps. What it lacks is what no repository keeps today, the recorded sessions.",
              "- An abstention is the right answer when the repository cannot know. The gap measured here is",
              "  what becomes answerable, not how often an agent makes things up.",
              "- Grading is mechanical (`grade()` in `eval/run.py`); the replies are in `eval/results.json`.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="claude-sonnet-5-5")
    parser.add_argument("--per-kind", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--budget", type=float, default=1.0, help="USD cap per agent run")
    parser.add_argument("--list", action="store_true", help="print the questions and exit")
    parser.add_argument("--only", help="run only the questions whose id starts with this (smoke test)")
    args = parser.parse_args()

    questions = build_questions(args.per_kind)
    if args.list:
        print(json.dumps(questions, indent=2, ensure_ascii=False))
        return
    if args.only:
        questions = [q for q in questions if q["id"].startswith(args.only)]
    claude = shutil.which("claude")
    if not claude:
        sys.exit("the claude CLI is not on PATH")
    base = tempfile.mkdtemp(prefix="hindsight-eval-")
    try:
        copies, no_mcp, shas = make_copies(base)
        jobs = [(condition, q) for q in questions for condition in ("with", "without")]
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futures = {pool.submit(ask, claude, args.model, condition, copies[condition], no_mcp, q, args.budget, shas): (condition, q)
                       for condition, q in jobs}
            for future in concurrent.futures.as_completed(futures):
                condition, q = futures[future]
                out = future.result()
                verdict = grade(q, out["reply"])
                results.append(dict(out, id=q["id"], kind=q["kind"], condition=condition, verdict=verdict))
                print("%-8s %-20s %-9s $%.2f %s" % (condition, q["id"], verdict, out["cost_usd"], out["error"] or ""), flush=True)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    results.sort(key=lambda r: (r["id"], r["condition"]))
    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump({"model": args.model, "questions": questions, "results": results}, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    with open(os.path.join(HERE, "RESULTS.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(report(args.model, questions, results))
    print("\nwrote eval/results.json and eval/RESULTS.md")


if __name__ == "__main__":
    main()
