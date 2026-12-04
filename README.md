# Hindsight

**The black box your repo ships with. `git blame` tells you *who* — Hindsight tells you *why*, and what it cost.**

### ▶ [Open the live black box](https://juan-luca.github.io/hindsight/): nothing to install

The committed graph of this repository, loaded into **Relate compiled to WebAssembly in
your browser tab**. Replay how the repo was built, event by event; click a file and ask
why it exists; run your own Cypher, vector search and full-text search included.

- **▶ replay** plays the build as a film: a chapter per session, a running bill, errors
  that turn from red to green when their fix arrives, and a long pause on the prompt
  where a secret was pasted ([start it on load](https://juan-luca.github.io/hindsight/?play)).
- **Any repository that has Hindsight** opens in the same page, straight from GitHub:
  `https://juan-luca.github.io/hindsight/?repo=<owner>/<name>` (add `/sub/dir` if the
  store is not at the root). The second dataset in this repo is one click:
  [`?repo=juan-luca/hindsight/examples/relate-ideas`](https://juan-luca.github.io/hindsight/?repo=juan-luca/hindsight/examples/relate-ideas).

> **This repository records itself.** [`graph/`](graph/) is the real history of Hindsight
> being built by the agent it records: 5 sessions, about 500 nodes and 1,600 relationships
> at the time of writing. It includes the moment a real GitHub token was pasted mid-session
> and the recorder committed it as `[REDACTED:GITHUB_TOKEN]`, and the sessions in which an
> agent answered a provenance question by querying this graph over MCP.

## Use case

AI agents now write a large share of the code in many repositories. The questions that
matter six weeks later have their answers in a chat session that is gone:

- *Why does this file exist? What was the agent told before it wrote it?*
- *Which conversation, and which tool call, produced this commit?*
- *What did this file cost, on which model?*
- *Didn't we hit this exact error before? What fixed it?*

Hindsight records every Claude Code session **live, through the repo's own hooks**, into
an **embedded [Relate](https://github.com/relatedb/relate) graph that is committed to the
repository, next to the code it explains**. The relationships that matter are the causal
ones, from what the human asked to what shipped:

```
(Prompt)─[:TRIGGERED]─▶(ToolCall)─[:WROTE]─▶(File)◀─[:CHANGED]─(Commit)
   │                       │                  ▲                    ▲
   │                       └──────────[:COMMITTED]─────────────────┘
   └─[:IN_SESSION]─▶(Session)─[:SPENT $]─▶(File)    (Session)─[:USED $]─▶(Model)
(Episode: error)─[:RAISED_BY|FIXED_BY]─▶(ToolCall)   (Episode)─[:SIMILAR_TO]─▶(Episode)
```

Who benefits: the reviewer who asks *why is this here?*, the maintainer who asks *what
fixed this last time?*, the lead who asks *what did this module cost?*, and the next
agent session, which queries the same graph **over MCP** before it touches the code.

## How it uses Relate

- **Mode: directory**, with the JSON snapshot codec (`--snapshot-format json`).
- **Why this mode:** the store has to be *committed and reviewed with the code*. A
  directory store with the JSON codec is one readable file, [`graph/graph.json`](graph/graph.json),
  that diffs in a pull request and travels with every clone and fork. A single `.rl` file
  would be an opaque binary in git; an in-memory graph would die with the session it is
  supposed to remember. The same directory is opened three ways: embedded in-process by
  the ingester (`relate-db`), read-only and live by `relate serve` for the agent (MCP)
  and for people (Bolt, HTTP), and loaded into Relate-WASM by the [live page](viewer/).
- **What the graph models:** `Session`, `Prompt`, `ToolCall`, `File`, `Commit`, `Model`
  and `Episode` (an error and its fix), joined by `TRIGGERED`, `WROTE`, `READ`,
  `COMMITTED`, `CHANGED`, `YIELDED`, `SPENT`, `USED`, `RAISED_BY`, `FIXED_BY`,
  `SIMILAR_TO`. Schema: [`docs/SCHEMA.md`](docs/SCHEMA.md).
- **Relate features the use case stands on:** multi-hop Cypher (`why`), a **vector
  index** queried with `db.index.vector.queryNodes` (`recall`), a **full-text index**
  queried with `db.index.fulltext.queryNodes` (`search`), `shortestPath` (`link`),
  uniqueness **constraints** on every node key, read-only `live` opens that follow the
  writer, `relate serve` over **MCP, Bolt and HTTP**, and the **WebAssembly** build.

More in [Why Relate, in detail](#why-relate-in-detail).

## Setup and run

Judges: about 5 minutes, or zero with the [live page](https://juan-luca.github.io/hindsight/).

Tested on a clean clone on Windows 10 (Git Bash and PowerShell) and macOS. Nothing to
configure, no API key, no account.

**1. Look at the graph with nothing installed.** The store is plain JSON:
[`graph/graph.json`](graph/graph.json) (nodes and relationships) and
[`graph/manifest.json`](graph/manifest.json).

**2. Get the Relate CLI** (one binary, v1.0.1). Pinned on purpose, like the Python
package (`relate-db==1.0.1`) and the live page (`relate-wasm@1.0.1`): a store opened by
Relate 1.5 cannot be opened again by 1.0.1 without an offline migration, so every piece
uses the release this was verified with.

```bash
# macOS / Linux: download, verify against the release's SHA256SUMS, put on PATH
v=v1.0.1; os=$(uname -s | tr '[:upper:]' '[:lower:]')
case $(uname -m) in x86_64|amd64) arch=amd64 ;; *) arch=arm64 ;; esac
f=relate-$os-$arch; base=https://github.com/relatedb/relate/releases/download/$v
mkdir -p ~/.local/bin && cd ~/.local/bin
curl -sSfLO "$base/$f" && curl -sSfL "$base/SHA256SUMS" | grep "  $f\$" > "$f.sum"
{ sha256sum -c "$f.sum" || shasum -a 256 -c "$f.sum"; } && mv "$f" relate && chmod +x relate
cd - >/dev/null; export PATH="$HOME/.local/bin:$PATH"
```

```powershell
# Windows (PowerShell): download, verify against the release's SHA256SUMS, put on PATH
$v = "v1.0.1"; $dir = "$HOME\.local\bin"; New-Item -ItemType Directory -Force $dir | Out-Null
$base = "https://github.com/relatedb/relate/releases/download/$v"
Invoke-WebRequest "$base/relate-windows-amd64.exe" -OutFile "$dir\relate.exe" -UseBasicParsing
Invoke-WebRequest "$base/SHA256SUMS" -OutFile "$env:TEMP\SHA256SUMS" -UseBasicParsing
$want = (Select-String -Path "$env:TEMP\SHA256SUMS" -Pattern "relate-windows-amd64.exe").Line.Split(" ")[0]
(Get-FileHash "$dir\relate.exe" -Algorithm SHA256).Hash.ToLower() -eq $want   # must print True
$env:Path = "$dir;$env:Path"
```

**3. Run the Cypher tour** over the committed store ([`queries/`](queries/), 10 questions):

```bash
make tour                                   # or, without make:
for q in queries/*.cypher; do echo "== $q"; relate query -d ./graph --markdown < "$q"; done
```

```powershell
# PowerShell (cmd's < passes the file untouched; PowerShell pipes would add a BOM)
foreach ($q in Get-ChildItem queries\*.cypher) { "== $($q.Name)"; cmd /c "relate query -d ./graph --markdown < queries\$($q.Name)" }
```

**4. Ask it things with the CLI** (Python 3.9+):

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/hindsight why hindsight/embed.py
.venv/bin/hindsight blame
.venv/bin/hindsight recall "No such file or directory"
.venv/bin/hindsight search "token github"
.venv/bin/hindsight link hindsight/record.py viewer/index.html
```

```powershell
py -m venv .venv; .venv\Scripts\pip install -e .
.venv\Scripts\hindsight why hindsight/embed.py
.venv\Scripts\hindsight blame
.venv\Scripts\hindsight recall "No such file or directory"
.venv\Scripts\hindsight search "token github"
.venv\Scripts\hindsight link hindsight/record.py viewer/index.html
```

**5. Explore it live.** `make serve` (or `hindsight serve`) opens the store read-only on
loopback: Bolt `:7687` for [neo4j-browser](https://browser.neo4j.io) (connect to
`bolt://localhost:7687`, no auth), HTTP Query API v2 on `:7474` (database `neo4j`) and MCP
on `:7475`. `make view` serves the [live page](viewer/) locally on
<http://localhost:8787/viewer/>: the same store, loaded into Relate-WASM in the tab.

**6. Let an agent ask its own past.** Open Claude Code in the clone and approve the
`hindsight` MCP server from [`.mcp.json`](.mcp.json). Ask *"which session and tool call
produced commit 939ffaf?"*. The agent answers with the chain from
`mcp__hindsight__read_cypher`, and that session is itself recorded (`queries/80`).

## Where the data lives

| Path | What it is |
| --- | --- |
| [`graph/graph.json`](graph/graph.json) | **The persistent Relate store** (directory mode, JSON snapshot codec): every node, relationship, index and constraint. Open it with `relate query -d ./graph`. |
| [`graph/manifest.json`](graph/manifest.json) | The store's manifest. Locks and the WAL are per-machine and git-ignored. |
| [`.hindsight/events/`](.hindsight/events/) | The raw recording: one redacted JSON line per hook event, per session. `hindsight ingest` rebuilds `graph/` from it. |
| [`.hindsight/usage/`](.hindsight/usage/) | Per-session cost and error summaries taken from the agent transcripts, which never leave the machine. |
| [`queries/`](queries/) | The Cypher tour. |

## Ask it things

Real output from this repository:

```console
$ hindsight why hindsight/embed.py
why does hindsight/embed.py exist?

● 2026-11-14 22:58 · session ad10c137 asked:
  "luego subi un repo nuevo a github de juan-luca con el pat [REDACTED:GITHUB_TOKEN]"
    ↳ Edit at 2026-11-14 23:16
    ⇒ committed 939ffaf Close the loop: the agent can now query its own past
● 2026-11-15 15:19 · session 26f62b84 asked:
  "Lee el recado ~/.claude/… y despues la nota ~/.claude/…, y segui de punta a punta …"
    ↳ Edit at 2026-11-15 15:27 +30/-0
    ⇒ committed 8c3e03a The agent asks its own past: MCP self-query, real prices, seen-before…
● cost (estimate): 4,499 output tokens · $0.91 across 2 session(s)

$ hindsight blame
file                     writes  sess   out-tok    $est  because
hindsight/cli.py             12     2    14,092   $1.70  Lee el recado ~/.claude/… y despues…
README.md                    10     2    15,762   $1.25  Lee el recado ~/.claude/… y despues…
hindsight/backfill.py         8     2    11,928   $1.19  Lee el recado ~/.claude/… y despues…
…

$ hindsight recall "No such file or directory"
0.91  [fixed]  2026-11-15 01:57  Bash cat /nonexistent/hindsight-test-file.txt → … No such file…
      fixed by Bash at 2026-11-15 01:57: tail -2 .hindsight/events/ad10c137-….jsonl | head -c 800

$ hindsight search "token github"
1.16  2026-11-14 22:58 · session ad10c137 asked:
      "luego subi un repo nuevo a github de juan-luca con el pat [REDACTED:GITHUB_TOKEN]"
      ↳ wrote .github/workflows/hindsight-pr.yml, Makefile, README.md, docs/SCHEMA.md (+9 more)
      ⇒ committed 022c913, 939ffaf

$ hindsight link hindsight/record.py viewer/index.html
how are hindsight/record.py and viewer/index.html connected? (2 hops)
  file     hindsight/record.py
     │ CHANGED
  commit   a967c3d Publish safely, judge easily: privacy gate, sharper fixes, Windows-re…
     │ CHANGED
  file     viewer/index.html
```

(The prompts are in Spanish because that is how the operator works; `~/.claude/…` is the
privacy pass at work — see [Privacy](#privacy).)

| Question | How |
| --- | --- |
| Why does this file exist? Who asked for it? | `hindsight why <path>` · `queries/20` |
| Which conversation and tool call produced this commit? | `queries/40` · the `COMMITTED` edge |
| What did each file / model / session cost? | `hindsight blame` · `queries/50` |
| Have we seen this error? What fixed it? | `hindsight recall "<error>"` · `queries/60`, `queries/70` |
| Which conversation talked about this? What came out of it? | `hindsight search "<words>"` · `queries/90` (full-text index) |
| Why do these two files travel together? | `hindsight link <a> <b>` · `queries/95` (`shortestPath`) |
| When did an agent consult this history, and with what Cypher? | `queries/80` |
| What happened lately in this repo? | `hindsight digest` (injected at every session start) |
| Why does this PR's diff exist? | `hindsight prdiff` · the [PR Action](.github/workflows/hindsight-pr.yml) |

## Why Relate, in detail

The core question, *why does this file exist?*, is a multi-hop causal path:
`Prompt → ToolCall → File ← Commit`, extended by `COMMITTED`, `YIELDED`, `SPENT`, `USED`
and `SIMILAR_TO`. A property graph answers it natively; a log, a SQL table or a vector
store does not. Relate gives that graph with properties nothing else combines:

- **It is embedded and serverless.** The recorder is a stdlib-only hook script and the
  ingester opens the store in-process (`relate-db`). An always-on, per-repository black
  box cannot depend on a running database server.
- **The store is a directory you can commit.** With the JSON snapshot codec
  (`--snapshot-format json`), `graph/graph.json` is human-readable and diffs in a pull
  request: the history is reviewed and versioned with the code it explains. Only
  `graph.json` and `manifest.json` travel in git; locks and the WAL are per-machine.
- **Cypher and vectors in one engine.** `Episode` nodes carry a 256-dim embedding under
  `CREATE VECTOR INDEX`; `hindsight recall` and `queries/70` use
  `db.index.vector.queryNodes`, and `SIMILAR_TO` is computed in Cypher with
  `vector.similarity.cosine`. Graph traversal and similarity search in the same query, no
  second database.
- **Full-text and constraints in the same store.** `CREATE FULLTEXT INDEX` over what the
  human asked and the agent answered (`hindsight search`, `queries/90`), and one
  uniqueness constraint per node key, so replaying the recording can never duplicate a
  session, a prompt or a commit. Indexes and constraints are part of `graph.json`.
- **Built-in surfaces.** `relate serve` exposes the same store over Bolt (neo4j-browser),
  the HTTP Query API and MCP, so the black box is reachable by people and by agents.
- **The same engine in the browser.** The [live page](viewer/) loads `graph.json` into
  `@relate/relate-wasm` and runs the tour there: Cypher, the vector index and the
  full-text index, with no server behind it.

### Which mode, and why

| Need | Relate mode | Why |
| --- | --- | --- |
| Record and ingest | **Embedded**, directory store, JSON snapshot codec | In-process, zero infrastructure, diffable and committable |
| Answer the agent during a session | **`relate serve --mcp stdio --read-only=live`** (launched by `.mcp.json`) | Read-only: the agent can never alter its own history; `live` follows the WAL, so a `hindsight ingest` mid-session is visible at once |
| Explore with tools | **`relate serve --bolt --http --mcp --read-only=live --auth none`** on 127.0.0.1 | neo4j-browser and HTTP clients work unchanged; no auth only because it binds to loopback and the data is the public, committed store |
| Query from scripts and CI | **`relate query -d ./graph`** and `relate.connect(..., read_only=True)` | The digest hook and the PR Action read while an ingest writes (single writer, many readers) |
| Show it to anyone | **In memory, in the browser** (`@relate/relate-wasm`), loaded from the committed `graph.json` | A private copy per visitor: nothing to install, nothing to host, and visitors can even write to it |

## What makes it different

Hindsight starts from the *Agent Trace Warehouse* idea in the hackathon's own
[relate-ideas](https://github.com/jexp/relate-ideas) list, agent traces as a graph, and
takes it somewhere else. A warehouse ships traces to a central place for later analysis;
Hindsight makes three different design choices:

1. **Provenance per repository, committed and versioned with the code.** The graph lives
   in the repo, travels with every clone and fork, is reviewed in PRs, and survives
   history rewrites (`ingest` prunes commits that no longer exist). No warehouse to
   provision, nothing leaves the repository.
2. **Recorded live by hooks, not exported after the fact.** Claude Code's own hooks
   (`SessionStart`, `UserPromptSubmit`, `PostToolUse`, `PostToolUseFailure`, `Stop`,
   `SessionEnd`) append one redacted line per event as the session runs, on macOS, Linux
   and Windows. The commit an agent makes is linked to the exact tool call that made it.
3. **The agent queries its own past over MCP.** The repo ships the `.mcp.json`, a
   session-start memory digest and an agent skill, so the next session answers *why*
   with evidence from the graph — and those self-queries are recorded too.

## Does it change what an agent can answer?

Measured, not claimed: [`eval/RESULTS.md`](eval/RESULTS.md), reproducible with
`python eval/run.py`. Thirteen provenance questions generated from the graph (which
session made this commit, what did the human ask before this file was written, what did
this file cost, which session wrote it, how many calls failed) were put to the same
headless agent (`claude-sonnet-5-5`) in two copies of this repository.

| | correct | abstained | wrong |
| --- | --- | --- | --- |
| **with Hindsight** (the repo as it is) | **12/13** | 0 | 1 |
| **without** (recording removed from the tree and from every commit) | **0/13** | 13 | 0 |

Read it for what it is. Without the recording the agent did the right thing and said
*the repository cannot tell me*, thirteen times: these questions have no answer in code,
docs and `git log`. With it, twelve are answered with evidence, and one is answered
wrong (the agent missed three error episodes of one session). One run per question, on
the questions Hindsight is built for, on its own repository.

The first version of this experiment taught something too: with the recording removed
only from the working tree, the "without" agent scored 12/13 as well. It found the
event logs in git's objects and read the history from there, with no MCP server and no
instructions. A black box that is plain files in the repository gets used.

### And does it change what the agent does?

A second experiment, on a constructed project ([`eval/behaviour/`](eval/behaviour/),
`python eval/behaviour/run.py`): one recorded session does a task, then fresh sessions
get the same task for another account, with the black box that session left and without
it. Same model, tools and prompt; the prompt never mentions Hindsight. Three runs per arm.

| What the next session needs | with the black box | without it |
| --- | --- | --- |
| Is **in the code** (three undocumented setup steps) | 3/3 right, 3 tool calls | 3/3 right, 3 tool calls |
| Is **not in the code** (a rule the human gave in a past session: *"converted the way finance accepts it, as we did for consulting"*) | **3/3 right**, asked the black box on its own in 3/3 | **0/3 right** (used the tool's default, and said it was guessing) |

Both halves are the result. When the code holds the answer, an agent reads the code
and the black box changes nothing: no fewer steps, no lower cost. When the answer was
only ever said in a conversation, the black box is the difference between the right
number and the default one. In a first version the two options had telling names and
the agent without memory guessed right three times out of three; that run is published
next to the final one in [`eval/behaviour/RESULTS.md`](eval/behaviour/RESULTS.md), with
the limits (a small constructed project, few runs).

## It works on a repository it did not write

[`examples/relate-ideas/`](examples/relate-ideas/) is the black box of two real agent
sessions on a clone of [`jexp/relate-ideas`](https://github.com/jexp/relate-ideas), the
hackathon's own list of ideas: `hindsight init`, one session that wrote a new idea and
was denied `git`, one that committed it, `hindsight ingest`. The store answers who
asked for the file, which call committed it and which errors are still open.
[Open it in the live page](https://juan-luca.github.io/hindsight/?repo=juan-luca/hindsight/examples/relate-ideas).

## How it works

1. **Record** — [`.claude/settings.json`](.claude/settings.json) pipes every hook event
   through [`hindsight/hook.sh`](hindsight/hook.sh), a portable launcher that finds a
   working Python (on Windows, Git Bash's `python3` can be the Microsoft Store stub), into
   [`hindsight/record.py`](hindsight/record.py): stdlib-only, fail-open, one secret-redacted,
   path-scrubbed JSON line per event in [`.hindsight/events/`](.hindsight/events/),
   appended under a file lock (parallel tool calls fire hooks concurrently).
2. **Ingest** — [`hindsight/ingest.py`](hindsight/ingest.py) replays the events, the git
   history and the agent transcripts into [`graph/`](graph/). Idempotent (`MERGE` on
   stable ids). Transcripts never leave the machine: each session's cost and episodes are
   summarized into [`.hindsight/usage/`](.hindsight/usage/), so a fresh clone rebuilds the
   same graph.
3. **Ask** — the `hindsight` CLI, Cypher, neo4j-browser, the viewer, or the agent itself.
4. **Close the loop** — the `SessionStart` digest, the
   [skill](.claude/skills/hindsight/SKILL.md), the MCP server and the PR Action.

Data model: [`docs/SCHEMA.md`](docs/SCHEMA.md).

## The money trail

Costs come from the agent's own transcripts (per-message `usage`, cache reads and 5-minute
and 1-hour cache writes), priced by [`hindsight/pricing.json`](hindsight/pricing.json)
(public list prices, editable) and attributed to the files each message wrote. The
estimate is checked against reality: for session `512bfbd6` it reproduces Claude Code's
own reported cost, $0.2128911, exactly (`tests/test_pipeline.py::PricingTest`). A
session whose transcript was not kept on the recording machine still has its prompts,
calls and commits, but no cost: here, one of the five (`d0ed6f64`) is shown without one
rather than guessed.

## Privacy

The history is public the moment it is pushed, so it is scrubbed **before touching disk**:

- secrets (API keys, tokens, bearer headers, passwords, private keys, plus anything
  matching `HINDSIGHT_REDACT`) become `[REDACTED:…]`;
- machine paths become `.` (the repo), `~` (home), `<tmp>`; the user's Claude config tree
  becomes `~/.claude/…`; the account name on its own becomes `<user>`; messages relayed
  from other sessions lose their routing metadata;
- names you never want published go in `.hindsight/private.local` (git-ignored, one regex
  per line) and become `[PRIVATE]` — without ever being typed into a recorded command.

`hindsight scrub` re-applies the current rules to the whole history; `hindsight scrub
--check` (or `make scrub`) is the pre-push gate: it exits 1 if anything still looks
personal or would be rewritten. Known-safe synthetic values live in
[`.hindsight/privacy-allow.txt`](.hindsight/privacy-allow.txt).

The owner decides what is on the record. `HINDSIGHT_DISABLE=1` switches recording off
for a session before it starts; `hindsight offrecord <session>` takes one off the record
after the fact: it stops recording it, deletes what it left and lists it in the
git-ignored `.hindsight/offrecord.local`. Two sessions of this repository were taken off
the record that way, a planning session and one about unrelated work; every session that
wrote code is in the graph.

## Put a black box in your repo (2 minutes)

```bash
pip install git+https://github.com/juan-luca/hindsight   # the CLI (needs relate-db)
cd /path/to/your/repo
hindsight init     # recorder + hooks + .mcp.json + skill; stdlib-only, fail-open
# ...use Claude Code normally; sessions land in .hindsight/events/ ...
hindsight ingest   # build/refresh graph/ (needs the relate CLI once, for the JSON codec)
hindsight why src/whatever.py
```

`init` copies a standalone recorder into `.hindsight/` — the target repo takes **zero
runtime dependencies**; only ingesting and querying need `relate-db`. It upgrades older
Hindsight hooks in place, leaves your other hooks alone, and adds `.gitignore` rules so
machine-local state (transcript index, private terms, the store's WAL and locks) never
gets committed.

## Windows notes

- No `make`? Every target is one command:

  | make | without make (Git Bash; PowerShell: `.venv\Scripts\…`) |
  | --- | --- |
  | `make graph` | `.venv/Scripts/hindsight.exe ingest` |
  | `make tour` | the `for` / `foreach` loops in step 3 above |
  | `make serve` | `.venv/Scripts/hindsight.exe serve` |
  | `make view` | `.venv/Scripts/python.exe -m http.server 8787` |
  | `make test` | `.venv/Scripts/python.exe -m unittest discover -s tests` |
  | `make scrub` | `.venv/Scripts/hindsight.exe scrub --check` |

- Claude Code runs hooks through Git Bash's `sh`, but it spawns MCP servers directly,
  and outside Git Bash there is no `sh` on PATH. So `.mcp.json` starts the server through
  `git` (a one-off `!` alias, which git runs with its own bundled `sh` from the top of
  the repo): it works from PowerShell, cmd, Git Bash, macOS and Linux alike. The
  launcher finds `.venv\Scripts\python.exe` or a real `python`/`py`, and `relate` on PATH
  or in `~/.local/bin`. `.gitattributes` keeps `hook.sh` LF-only.
- Behind a TLS-inspecting proxy, `pip` may fail with a certificate error; use the
  system trust store: `set PIP_USE_FEATURE=truststore` (PowerShell:
  `$env:PIP_USE_FEATURE="truststore"`) before `pip install -e .`.
- `relate telemetry off` opts out of Relate's anonymous usage metrics.

## Status

Working and tested (44 tests, `make test`, plus `node tests/viewer_smoke.mjs` for the
live page's engine path): live recording on macOS/Linux/Windows, redaction and privacy
gate, off-the-record sessions, incremental ingest (events + git + transcripts),
tool-call → commit provenance, cost per file/session/model, error episodes with vector
recall and `SIMILAR_TO`, full-text search over the conversations, shortest-path links,
memory digest hook, agent skill, MCP self-query, `init` for any repo, PR provenance
Action, Cypher tour, the live page on Relate-WASM, Bolt/HTTP/MCP serving, a with/without
measurement and a second recorded repository. Built for the
[Relate by Neo4j Hackathon](https://relate.devpost.com/) — [submission
notes](docs/SUBMISSION.md), [demo script](docs/VIDEO.md).

## AI use (disclosure)

Hindsight was designed and built with Claude Code (Anthropic's Claude models), with a
human operator directing every session — and it was recorded by itself: the prompts,
tool calls, costs and commits of the sessions that wrote this code are the committed
dataset in `graph/`. The operator reviewed and approved what was published.

## License

MIT — see [LICENSE](LICENSE).
