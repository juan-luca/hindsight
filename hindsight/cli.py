#!/usr/bin/env python3
"""Hindsight CLI — ask the repo's flight recorder.

  hindsight why <file>      the prompts, sessions and commits behind a file
  hindsight blame [file]    tokens and estimated USD per file (git blame for cost)
  hindsight recall "text"   similar past error episodes, and what fixed them
  hindsight digest          short memory digest (used as a SessionStart hook)
  hindsight ingest          replay events + git + transcripts into graph/
  hindsight init [dir]      install the recorder into any repository
  hindsight prdiff          provenance of the files changed vs a base ref
  hindsight scrub [--check] privacy pass over the recorded history
  hindsight serve           Bolt (7687) + HTTP (7474) + MCP (7475) on graph/
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

if __package__:
    from . import ingest as ingest_mod
    from . import privacy as privacy_mod
    from .embed import embed
    from .embed import error_signature
else:  # run as a script: python3 hindsight/cli.py
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ingest as ingest_mod
    import privacy as privacy_mod
    from embed import embed
    from embed import error_signature

PKG_DIR = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- helpers

def open_db(repo, read_only=True):
    try:
        import relate
    except ImportError:
        sys.exit("relate-db is not installed. Run: pip install relate-db==1.0.1")
    store = os.path.join(repo, "graph")
    if not os.path.exists(os.path.join(store, "manifest.json")):
        sys.exit(
            "no graph at %s — run `hindsight ingest` first" % store
        )
    if read_only:
        try:
            return relate.connect(store, read_only=read_only)
        except relate.RelateError:
            # A fresh clone carries only the snapshot (graph.json + manifest),
            # which read-only mode refuses; a writable open loads it fine.
            pass
    return relate.connect(store)


def norm_target(repo, path):
    """Best-effort repo-relative spelling of a user-supplied path."""
    rel = ingest_mod.make_rel_path(repo)(path, os.getcwd())
    return rel or path.replace(os.sep, "/")


def short(text, width):
    text = (text or "").replace("\n", " ").strip()
    return text if len(text) <= width else text[: width - 1] + "…"


def day(ts):
    return (ts or "")[:16].replace("T", " ")


def usd(value):
    return "$%.2f" % value if value is not None else "—"


# ---------------------------------------------------------------- why

def cmd_why(args):
    repo = ingest_mod.find_repo()
    target = norm_target(repo, args.path)
    db = open_db(repo)
    try:
        rows = list(
            db.execute(
                "MATCH (p:Prompt)-[:TRIGGERED]->(t:ToolCall)-[:WROTE]->"
                "(f:File {path: $path}) "
                "MATCH (t)-[:IN_SESSION]->(s:Session) "
                "WITH s, p, t ORDER BY t.ts "
                "WITH s, p, collect([t.tool, t.ts, t.ok, t.added, t.removed]) AS calls "
                "RETURN s.id AS sid, p.id AS pid, p.ts AS ts, p.text AS text, "
                "p.answer AS answer, calls "
                "ORDER BY p.ts",
                {"path": target},
            )
        )
        # The full causal chain: the prompt's own tool calls committed it.
        landed = {}
        for row in db.execute(
            "MATCH (p:Prompt)-[:TRIGGERED]->(:ToolCall)-[:COMMITTED]->(c:Commit)"
            "-[:CHANGED]->(:File {path: $path}) "
            "RETURN DISTINCT p.id AS pid, c.sha AS sha, c.message AS message",
            {"path": target},
        ):
            landed.setdefault(row["pid"], []).append(row)
        commits = list(
            db.execute(
                "MATCH (c:Commit)-[:CHANGED]->(:File {path: $path}) "
                "RETURN c.sha AS sha, c.ts AS ts, c.author AS author, "
                "c.message AS message ORDER BY c.ts",
                {"path": target},
            )
        )
        cost = db.execute(
            "MATCH (s:Session)-[r:SPENT]->(:File {path: $path}) "
            "RETURN sum(r.tokens_out) AS tokens, sum(r.usd) AS usd, "
            "count(DISTINCT s) AS sessions",
            {"path": target},
        ).fetchone()
    finally:
        db.close()

    if not rows and not commits:
        print("hindsight knows nothing about %s (yet)" % target)
        return
    print("why does %s exist?\n" % target)
    for row in rows:
        print("● %s · session %s asked:" % (day(row["ts"]), row["sid"][:8]))
        print('  "%s"' % short(row["text"], 160))
        for tool, ts, ok, added, removed in row["calls"]:
            delta = " +%s/-%s" % (added or 0, removed or 0) if added is not None else ""
            print("    ↳ %s at %s%s%s" % (tool, day(ts), delta, "" if ok else "  (FAILED)"))
        for commit in landed.get(row["pid"], []):
            print("    ⇒ committed %s %s" % (commit["sha"][:7], short(commit["message"], 70)))
        if row["answer"]:
            print('    agent: "%s"' % short(row["answer"], 150))
    if rows:
        print()
    if commits:
        print("● commits that changed it:")
        for c in commits:
            print(
                "  %s  %s  %s — %s"
                % (c["sha"][:7], day(c["ts"]), c["author"], short(c["message"], 80))
            )
        print()
    if cost and cost["tokens"]:
        print(
            "● cost (estimate): %s output tokens · %s across %d session(s)"
            % ("{:,}".format(int(cost["tokens"])), usd(cost["usd"]), cost["sessions"])
        )
    if not rows:
        print("(no recorded agent session wrote this file: it predates the recorder, was written by hand, or its session was kept off the record)")


# ---------------------------------------------------------------- blame

def cmd_blame(args):
    repo = ingest_mod.find_repo()
    db = open_db(repo)
    try:
        if args.path:
            target = norm_target(repo, args.path)
            rows = list(
                db.execute(
                    "MATCH (s:Session)-[r:SPENT]->(:File {path: $path}) "
                    "OPTIONAL MATCH (p:Prompt)-[:IN_SESSION]->(s) "
                    "WITH s, r, p ORDER BY p.ts "
                    "WITH s, r, collect(p.text)[0] AS first_prompt "
                    "RETURN s.id AS sid, s.model AS model, r.tokens_out AS tokens, "
                    "r.usd AS usd, r.messages AS messages, first_prompt "
                    "ORDER BY r.usd DESC",
                    {"path": target},
                )
            )
            if not rows:
                print("no cost recorded for %s — run `hindsight ingest`" % target)
                return
            print("what did %s cost?\n" % target)
            total_t, total_u = 0, 0.0
            for row in rows:
                total_t += row["tokens"] or 0
                total_u += row["usd"] or 0.0
                print(
                    "  %s  %-22s %8s tok  %7s  %2d msg  \"%s\""
                    % (
                        row["sid"][:8],
                        short(row["model"], 22),
                        "{:,}".format(int(row["tokens"] or 0)),
                        usd(row["usd"]),
                        row["messages"] or 0,
                        short(row["first_prompt"], 60),
                    )
                )
            print(
                "\n  total: %s output tokens · %s (estimate, see hindsight/pricing.json)"
                % ("{:,}".format(total_t), usd(total_u))
            )
            return

        spent = {
            row["path"]: row
            for row in db.execute(
                "MATCH (s:Session)-[r:SPENT]->(f:File) "
                "RETURN f.path AS path, sum(r.tokens_out) AS tokens, "
                "sum(r.usd) AS usd, count(DISTINCT s) AS sessions"
            )
        }
        writes = {
            row["path"]: row["writes"]
            for row in db.execute(
                "MATCH (t:ToolCall)-[:WROTE]->(f:File) "
                "RETURN f.path AS path, count(t) AS writes"
            )
        }
        reasons = {}
        for row in db.execute(
            "MATCH (p:Prompt)-[:TRIGGERED]->(t:ToolCall)-[:WROTE]->(f:File) "
            "RETURN f.path AS path, p.text AS text ORDER BY t.ts"
        ):
            reasons[row["path"]] = row["text"]
    finally:
        db.close()

    paths = sorted(
        set(spent) | set(writes),
        key=lambda p: -(spent.get(p, {}).get("usd") or 0.0),
    )
    if not paths:
        print("nothing recorded yet — run `hindsight ingest` after a session")
        return
    print("%-42s %6s %5s %10s %8s  %s" % ("file", "writes", "sess", "out-tok", "$est", "because"))
    for path in paths[: args.top]:
        s = spent.get(path, {})
        print(
            "%-42s %6d %5d %10s %8s  %s"
            % (
                short(path, 42),
                writes.get(path, 0),
                s.get("sessions", 0),
                "{:,}".format(int(s.get("tokens") or 0)),
                usd(s.get("usd")),
                short(reasons.get(path, ""), 48),
            )
        )
    total = sum((s.get("usd") or 0.0) for s in spent.values())
    print("\ntotal attributed: %s (estimate — pricing.json; session overhead not shown)" % usd(total))


# ---------------------------------------------------------------- recall

def cmd_recall(args):
    repo = ingest_mod.find_repo()
    db = open_db(repo)
    try:
        rows = list(
            db.execute(
                "CALL db.index.vector.queryNodes('episode_embedding', $k, $v) "
                "YIELD node, score "
                "WITH node AS e, score WHERE score >= $floor "
                "OPTIONAL MATCH (e)-[:IN_SESSION]->(s:Session) "
                "OPTIONAL MATCH (e)-[:ABOUT]->(f:File) "
                "RETURN e.id AS id, e.text AS text, e.status AS status, e.ts AS ts, "
                "score, s.id AS sid, f.path AS path, "
                "e.fix_tool AS fix_tool, e.fix_ts AS fix_ts, "
                "e.fix_detail AS fix_detail "
                "ORDER BY score DESC",
                {"k": args.k, "v": embed(error_signature(args.text)), "floor": args.floor},
            )
        )
        # What the agent did between the failure and the call that fixed it:
        # the fix is often an earlier step, not the retry that finally passed.
        for row in rows:
            row = rows[rows.index(row)] = dict(row)
            row["steps"] = []
            if row["fix_tool"]:
                found = list(
                    db.execute(
                        "MATCH (e:Episode {id: $id})-[:RAISED_BY]->(a:ToolCall), "
                        "(e)-[:FIXED_BY]->(b:ToolCall) "
                        "MATCH p = (a)-[:NEXT*1..12]->(b) "
                        "RETURN [n IN nodes(p) | [n.tool, n.ok, n.command, n.file]] AS steps "
                        "ORDER BY length(p) LIMIT 1",
                        {"id": row["id"]},
                    )
                )
                if found:
                    row["steps"] = list(found[0]["steps"])[1:]
    finally:
        db.close()
    if not rows:
        print("no similar episode recorded — this one is new")
        return
    print('have we seen "%s" before?\n' % short(args.text, 70))
    for row in rows:
        print(
            "%.2f  [%s]  %s  %s"
            % (row["score"], row["status"] or "?", day(row["ts"]), short(row["text"], 110))
        )
        if row["fix_tool"]:
            detail = row["fix_detail"] or ""
            print(
                "      fixed by %s at %s%s"
                % (
                    row["fix_tool"],
                    day(row["fix_ts"]),
                    ": %s" % short(detail, 90) if detail else "",
                )
            )
            if len(row["steps"]) > 1:
                print("      what it took to get there:")
                for tool, ok, command, path in row["steps"]:
                    mark = " " if str(ok) == "True" else "x"
                    print("       %s %s %s" % (mark, tool, short(command or path or "", 150)))
        print()


def cmd_search(args):
    """Full-text search over the recorded conversations."""
    repo = ingest_mod.find_repo()
    db = open_db(repo)
    try:
        rows = list(
            db.execute(
                "CALL db.index.fulltext.queryNodes('prompt_text', $q) "
                "YIELD node AS p, score "
                "MATCH (p)-[:IN_SESSION]->(s:Session) "
                "OPTIONAL MATCH (p)-[:TRIGGERED]->(t:ToolCall)-[:WROTE]->(f:File) "
                "OPTIONAL MATCH (p)-[:TRIGGERED]->(:ToolCall)-[:COMMITTED]->(c:Commit) "
                "RETURN p.text AS text, p.ts AS ts, s.id AS sid, score, "
                "collect(DISTINCT f.path) AS files, "
                "collect(DISTINCT substring(c.sha, 0, 7)) AS commits "
                "ORDER BY score DESC LIMIT $k",
                {"q": args.text, "k": args.k},
            )
        )
    finally:
        db.close()
    if not rows:
        print('no recorded conversation mentions "%s"' % short(args.text, 60))
        return
    print('conversations about "%s"\n' % short(args.text, 60))
    for row in rows:
        print('%.2f  %s · session %s asked:' % (row["score"], day(row["ts"]), (row["sid"] or "")[:8]))
        print('      "%s"' % short(row["text"], 100))
        if row["files"]:
            more = "" if len(row["files"]) <= 4 else " (+%d more)" % (len(row["files"]) - 4)
            print("      ↳ wrote %s%s" % (", ".join(sorted(row["files"])[:4]), more))
        if row["commits"]:
            print("      ⇒ committed %s" % ", ".join(row["commits"]))
        print()


def _thing(db, repo, name):
    """Resolve a path or a commit sha (prefix) to (label, key, value)."""
    path = norm_target(repo, name)
    if list(db.execute("MATCH (f:File {path: $p}) RETURN f.path LIMIT 1", {"p": path})):
        return "File", "path", path
    shas = [row["sha"] for row in db.execute(
        "MATCH (c:Commit) WHERE c.sha STARTS WITH $s RETURN c.sha AS sha LIMIT 2", {"s": name})]
    if len(shas) == 1:
        return "Commit", "sha", shas[0]
    sys.exit("%s is not a recorded file or an unambiguous commit sha" % name)


def _step(node):
    labels = list(node.labels) if hasattr(node, "labels") else list(node.get("labels", []))
    props = dict(node) if not isinstance(node, dict) else node.get("properties", node)
    label = labels[0] if labels else "?"
    if label == "File":
        return "file     %s" % props.get("path")
    if label == "Commit":
        return "commit   %s %s" % (str(props.get("sha"))[:7], short(props.get("message"), 70))
    if label == "Prompt":
        return 'prompt   "%s"' % short(props.get("text"), 80)
    if label == "ToolCall":
        what = props.get("file") or props.get("description") or props.get("command") or ""
        return "call     %s %s" % (props.get("tool"), short(what, 70))
    if label == "Session":
        return "session  %s (%s)" % (str(props.get("id"))[:8], day(props.get("started_at")))
    if label == "Episode":
        return "error    %s" % short(props.get("signature"), 80)
    return "%-8s %s" % (label.lower(), props.get("id", ""))


def cmd_link(args):
    """Shortest path between two files or commits through the recorded history."""
    repo = ingest_mod.find_repo()
    db = open_db(repo)
    try:
        a = _thing(db, repo, args.a)
        b = _thing(db, repo, args.b)
        rows = list(
            db.execute(
                "MATCH (a:%s {%s: $a}), (b:%s {%s: $b}) "
                "MATCH p = shortestPath((a)-[:WROTE|TRIGGERED|COMMITTED|CHANGED|IN_SESSION|FIXED_BY|RAISED_BY|ABOUT*..8]-(b)) "
                "RETURN nodes(p) AS steps, [r IN relationships(p) | type(r)] AS edges"
                % (a[0], a[1], b[0], b[1]),
                {"a": a[2], "b": b[2]},
            )
        )
        steps = [_step(node) for node in rows[0]["steps"]] if rows else []
        edges = list(rows[0]["edges"]) if rows else []
    finally:
        db.close()
    if not steps:
        print("no recorded path between %s and %s" % (args.a, args.b))
        return
    print("how are %s and %s connected? (%d hops)\n" % (args.a, args.b, len(edges)))
    for index, step in enumerate(steps):
        print("  " + step)
        if index < len(edges):
            print("     │ %s" % edges[index])


# ---------------------------------------------------------------- digest

def cmd_digest(args):
    try:
        repo = ingest_mod.find_repo()
        db = open_db(repo)
    except SystemExit:
        if args.hook:
            return  # fail-open: no graph, no digest, no noise
        raise
    try:
        sessions = list(
            db.execute(
                "MATCH (s:Session) "
                "OPTIONAL MATCH (p:Prompt)-[:IN_SESSION]->(s) "
                "WITH s, p ORDER BY p.ts "
                "WITH s, count(p) AS prompts, collect(p.text)[0] AS first_prompt "
                "OPTIONAL MATCH (t:ToolCall)-[:IN_SESSION]->(s) "
                "RETURN s.id AS sid, s.started_at AS started, s.cost_usd AS usd, "
                "prompts, first_prompt, count(t) AS calls "
                "ORDER BY s.started_at DESC LIMIT 3"
            )
        )
        hot = list(
            db.execute(
                "MATCH (t:ToolCall)-[:WROTE]->(f:File) "
                "RETURN f.path AS path, count(t) AS writes "
                "ORDER BY writes DESC LIMIT 3"
            )
        )
        open_eps = list(
            db.execute(
                "MATCH (e:Episode {status: 'open'}) "
                "RETURN e.text AS text ORDER BY e.ts DESC LIMIT 2"
            )
        )
        solved = list(
            db.execute(
                "MATCH (e:Episode {status: 'fixed'}) "
                "RETURN e.signature AS signature, e.fix_detail AS fix "
                "ORDER BY e.ts DESC LIMIT 3"
            )
        )
        total = db.execute(
            "MATCH (s:Session) RETURN count(s) AS n, sum(s.cost_usd) AS usd"
        ).fetchone()
    except Exception:
        if args.hook:
            return
        raise
    finally:
        try:
            db.close()
        except Exception:
            pass

    if not sessions:
        if not args.hook:
            print("no sessions recorded yet")
        return
    lines = [
        "[hindsight] This repo records its own AI coding history in an embedded "
        "Relate graph (graph/). Memory digest:"
    ]
    lines.append(
        "- %d session(s) on record, est. spend %s" % (total["n"], usd(total["usd"]))
    )
    for s in sessions:
        lines.append(
            '- %s %s: "%s" (%d prompts, %d tool calls, %s)'
            % (
                day(s["started"]),
                s["sid"][:8],
                short(s["first_prompt"], 80),
                s["prompts"],
                s["calls"],
                usd(s["usd"]),
            )
        )
    if hot:
        lines.append(
            "- hottest files: "
            + ", ".join("%s (%d writes)" % (h["path"], h["writes"]) for h in hot)
        )
    for ep in open_eps:
        lines.append('- unresolved error: "%s"' % short(ep["text"], 90))
    for ep in solved:
        lines.append(
            '- solved before: "%s"%s'
            % (short(ep["signature"], 70), " → %s" % short(ep["fix"], 90) if ep["fix"] else "")
        )
    lines.append(
        "Query it: `hindsight why <file>` · `hindsight blame` · "
        "`hindsight recall \"<error>\"` (what fixed it last time) · "
        "`hindsight search \"<words>\"` (what was asked and decided in past sessions) "
        "— or Cypher via `relate query -d ./graph`."
    )
    print("\n".join(lines))


# ---------------------------------------------------------------- prdiff

def cmd_prdiff(args):
    repo = ingest_mod.find_repo()
    try:
        base = subprocess.run(
            ["git", "-C", repo, "merge-base", args.base, "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        changed = subprocess.run(
            ["git", "-C", repo, "diff", "--name-only", base, "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.split()
    except subprocess.CalledProcessError as exc:
        sys.exit("git failed: %s" % exc.stderr.strip())
    rel = ingest_mod.make_rel_path(repo)
    changed = [p for p in (rel(os.path.join(repo, c), repo) for c in changed) if p]
    if not changed:
        print("no changed files vs %s" % args.base)
        return
    db = open_db(repo)
    print("## Why this diff exists (hindsight provenance)\n")
    try:
        for path in changed:
            rows = list(
                db.execute(
                    "MATCH (p:Prompt)-[:TRIGGERED]->(t:ToolCall)-[:WROTE]->"
                    "(f:File {path: $path}) "
                    "MATCH (t)-[:IN_SESSION]->(s:Session) "
                    "RETURN DISTINCT s.id AS sid, p.ts AS ts, p.text AS text "
                    "ORDER BY p.ts DESC LIMIT 2",
                    {"path": path},
                )
            )
            cost = db.execute(
                "MATCH (:Session)-[r:SPENT]->(:File {path: $path}) "
                "RETURN sum(r.tokens_out) AS tokens, sum(r.usd) AS usd",
                {"path": path},
            ).fetchone()
            print("**`%s`**" % path)
            if rows:
                for row in rows:
                    print(
                        '- %s · session `%s`: "%s"'
                        % (day(row["ts"]), row["sid"][:8], short(row["text"], 120))
                    )
            else:
                print("- no recorded write (changed by a shell command, or outside a recorded session)")
            if cost and cost["tokens"]:
                print(
                    "- cost: %s output tokens, %s (estimate)"
                    % ("{:,}".format(int(cost["tokens"])), usd(cost["usd"]))
                )
            print()
    finally:
        db.close()


# ---------------------------------------------------------------- init

HOOK_EVENTS = (
    "SessionStart",
    "UserPromptSubmit",
    "PostToolUse",
    "PostToolUseFailure",
    "Stop",
    "SessionEnd",
)
LAUNCHER = 'sh "$CLAUDE_PROJECT_DIR/.hindsight/hook.sh" %s'


def mcp_server(launcher):
    """The MCP server entry for `.mcp.json`.

    Claude Code spawns MCP servers directly, not through a shell, and on
    Windows `sh` is only on PATH inside Git Bash. `git` is on PATH wherever
    Claude Code runs, and it runs a `!` alias with its own bundled sh from the
    top of the repository, so the same entry works on macOS, Linux and Windows.
    """
    return {
        "command": "git",
        "args": ["-c", "alias.hindsight-mcp=!sh %s mcp" % launcher, "hindsight-mcp"],
    }
GITIGNORE_RULES = (
    ".hindsight/tmp/",
    ".hindsight/*.local",
    "graph/.cypherlite/",
    "graph/.cypherlite.lock",
    "graph/.cypherlite.writer",
    "graph/wal/",
    "*.auth-token",
)
OURS = ("record.py", "hook.sh", "hindsight digest")


def _without_ours(entries):
    """Drop earlier hindsight hooks (any version) so init upgrades in place."""
    kept = []
    for entry in entries:
        hooks = [
            h for h in entry.get("hooks", [])
            if not any(mark in str(h.get("command", "")) for mark in OURS)
        ]
        if hooks:
            kept.append(dict(entry, hooks=hooks))
    return kept


def install_hooks(settings):
    """Wire the portable launcher into every hook event Hindsight records."""
    hooks = settings.setdefault("hooks", {})
    for event in HOOK_EVENTS:
        entries = _without_ours(hooks.get(event, []))
        commands = [{"type": "command", "command": LAUNCHER % "record"}]
        if event == "SessionStart":
            commands.append({"type": "command", "command": LAUNCHER % "digest"})
        entry = {"hooks": commands}
        if event in ("PostToolUse", "PostToolUseFailure"):
            entry["matcher"] = "*"
        entries.append(entry)
        hooks[event] = entries
    return settings


def _read_json(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except ValueError:
        sys.exit("%s is not valid JSON: fix it and rerun" % path)


def _write_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")


def cmd_init(args):
    target = os.path.abspath(args.dir or os.getcwd())
    if not os.path.isdir(target):
        sys.exit("not a directory: %s" % target)

    events_dir = os.path.join(target, ".hindsight", "events")
    os.makedirs(events_dir, exist_ok=True)
    keep = os.path.join(events_dir, ".gitkeep")
    if not os.path.exists(keep):
        open(keep, "w").close()
    for name in ("record.py", "hook.sh"):
        shutil.copyfile(os.path.join(PKG_DIR, name), os.path.join(target, ".hindsight", name))

    settings_path = os.path.join(target, ".claude", "settings.json")
    _write_json(settings_path, install_hooks(_read_json(settings_path)))

    mcp_path = os.path.join(target, ".mcp.json")
    mcp = _read_json(mcp_path)
    mcp.setdefault("mcpServers", {})["hindsight"] = mcp_server(".hindsight/hook.sh")
    _write_json(mcp_path, mcp)

    # A CRLF checkout (Windows, core.autocrlf=true) would break the launcher.
    attributes = os.path.join(target, ".gitattributes")
    rule = ".hindsight/hook.sh text eol=lf"
    current = ""
    if os.path.exists(attributes):
        with open(attributes, encoding="utf-8") as handle:
            current = handle.read()
    if rule not in current:
        with open(attributes, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(("" if not current or current.endswith("\n") else "\n") + rule + "\n")

    # Machine-local state never travels: the transcript index (home paths),
    # private terms, and the store's locks, WAL and serve token.
    ignore_path = os.path.join(target, ".gitignore")
    current = ""
    if os.path.exists(ignore_path):
        with open(ignore_path, encoding="utf-8") as handle:
            current = handle.read()
    have = set(current.splitlines())
    missing = [rule for rule in GITIGNORE_RULES if rule not in have]
    if missing:
        with open(ignore_path, "a", encoding="utf-8", newline="\n") as handle:
            if current and not current.endswith("\n"):
                handle.write("\n")
            handle.write("\n# hindsight: machine-local state (the history itself is committed)\n")
            handle.write("\n".join(missing) + "\n")

    skill_src = os.path.join(PKG_DIR, "skill.md")
    skill_dst = os.path.join(target, ".claude", "skills", "hindsight", "SKILL.md")
    if os.path.exists(skill_src):
        os.makedirs(os.path.dirname(skill_dst), exist_ok=True)
        shutil.copyfile(skill_src, skill_dst)

    print("hindsight installed into %s" % target)
    print("  recorder : .hindsight/record.py + hook.sh (stdlib-only, fail-open, any OS)")
    print("  hooks    : %s" % ", ".join(HOOK_EVENTS))
    print("  mcp      : .mcp.json -> relate serve --mcp stdio --read-only=live")
    print("  skill    : .claude/skills/hindsight/SKILL.md")
    print("\nnext steps:")
    print("  1. use Claude Code normally: sessions land in .hindsight/events/")
    print("  2. hindsight ingest       (build/update graph/; needs the relate CLI once)")
    print("  3. hindsight why <file> · blame · recall · scrub --check")
    print("  4. commit .hindsight/ and graph/ with your code")


# ---------------------------------------------------------------- plumbing

def cmd_ingest(args):
    ingest_mod.run()


def cmd_scrub(args):
    repo = ingest_mod.find_repo()
    changed, findings = privacy_mod.run(repo, check=args.check)
    if args.check and (findings or changed):
        if changed:
            print("  run `hindsight scrub` to apply the current rules before publishing")
        raise SystemExit(1)


def cmd_offrecord(args):
    """Take a session off the record: stop recording it and drop what it left."""
    repo = ingest_mod.find_repo()
    mark = args.session.strip()
    if len(mark) < 8:
        sys.exit("give at least the first 8 characters of the session id")
    path = os.path.join(repo, ".hindsight", "offrecord.local")
    known = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            known = [line.strip() for line in handle if line.strip()]
    if mark not in known:
        with open(path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(mark + "\n")
    removed = []
    for folder, ext in (("events", ".jsonl"), ("usage", ".json")):
        for name in sorted(os.listdir(os.path.join(repo, ".hindsight", folder))
                           if os.path.isdir(os.path.join(repo, ".hindsight", folder)) else []):
            if name.startswith(mark) and name.endswith(ext):
                os.remove(os.path.join(repo, ".hindsight", folder, name))
                removed.append("%s/%s" % (folder, name))
    print("session %s is off the record (.hindsight/offrecord.local, git-ignored)" % mark)
    for name in removed:
        print("  removed .hindsight/%s" % name)
    print("run `hindsight ingest` to drop it from graph/ if it was already ingested")


def cmd_serve(args):
    repo = ingest_mod.find_repo()
    store = os.path.join(repo, "graph")
    relate_cli = ingest_mod.relate_binary()
    if relate_cli is None:
        sys.exit(
            "the relate CLI is not on PATH: see README › Install "
            "(https://github.com/relatedb/relate/releases)"
        )
    if not os.path.isdir(os.path.join(store, ".cypherlite")):
        open_db(repo, read_only=False).close()  # a fresh clone: materialize the runtime
    cmd = [
        relate_cli, "serve", "--database", store,
        "--bolt", str(args.bolt), "--http", str(args.http), "--mcp", str(args.mcp),
        "--read-only=live", "--auth", "none",
    ]
    print(
        "serving %s read-only on 127.0.0.1, no auth · bolt :%d · http :%d (database neo4j) · mcp :%d"
        % (store, args.bolt, args.http, args.mcp)
    )
    raise SystemExit(subprocess.call(cmd))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        # Box-drawing and quotes in the output; Windows consoles default to cp1252.
        if hasattr(stream, "reconfigure") and (stream.encoding or "").lower() != "utf-8":
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        prog="hindsight",
        description="the black box your repo ships with — query your AI coding history",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("why", help="prompts, sessions and commits behind a file")
    p.add_argument("path")
    p.set_defaults(func=cmd_why)

    p = sub.add_parser("blame", help="tokens and estimated USD per file")
    p.add_argument("path", nargs="?")
    p.add_argument("--top", type=int, default=30)
    p.set_defaults(func=cmd_blame)

    p = sub.add_parser("recall", help="similar past error episodes and their fixes")
    p.add_argument("text")
    p.add_argument("-k", type=int, default=5)
    p.add_argument("--floor", type=float, default=0.55)
    p.set_defaults(func=cmd_recall)

    p = sub.add_parser("search", help="full-text search over the recorded conversations")
    p.add_argument("text")
    p.add_argument("-k", type=int, default=5)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("link", help="shortest path between two files or commits")
    p.add_argument("a")
    p.add_argument("b")
    p.set_defaults(func=cmd_link)

    p = sub.add_parser("digest", help="short memory digest of recorded sessions")
    p.add_argument("--hook", action="store_true", help="fail-open mode for SessionStart hooks")
    p.set_defaults(func=cmd_digest)

    p = sub.add_parser("ingest", help="replay events + git + transcripts into graph/")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("init", help="install the recorder into a repository")
    p.add_argument("dir", nargs="?")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("prdiff", help="provenance of files changed vs a base ref (markdown)")
    p.add_argument("--base", default="origin/main")
    p.set_defaults(func=cmd_prdiff)

    p = sub.add_parser("scrub", help="privacy pass over .hindsight/ (rewrite, or --check to audit)")
    p.add_argument("--check", action="store_true", help="change nothing; exit 1 on findings")
    p.set_defaults(func=cmd_scrub)

    p = sub.add_parser("offrecord", help="stop recording a session and drop its events")
    p.add_argument("session", help="session id, or its first 8+ characters")
    p.set_defaults(func=cmd_offrecord)

    p = sub.add_parser("serve", help="bolt + http + mcp on graph/")
    p.add_argument("--bolt", type=int, default=7687)
    p.add_argument("--http", type=int, default=7474)
    p.add_argument("--mcp", type=int, default=7475)
    p.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
