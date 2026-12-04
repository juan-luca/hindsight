# Devpost submission

Copy for the [Relate by Neo4j Hackathon](https://relate.devpost.com/) entry, section by
section as the Devpost form asks for it, then the map to the judging criteria. Deadline:
Friday 2026-12-11 18:00 PST (23:00 in Argentina). Public voting is open until 2026-12-16,
and the entry can be edited until the deadline, so it goes up as soon as it is ready.

## Form fields

- **Project name:** Hindsight
- **Tagline:** The black box your repo ships with. git blame tells you who; Hindsight
  tells you why, and what it cost. Replay it live in your browser, on Relate.
- **Which Relate mode does your project use?** Directory
- **Try it out:** `https://juan-luca.github.io/hindsight/` (live, nothing to install) ·
  `https://github.com/juan-luca/hindsight`
- **Built with:** relate, neo4j, cypher, python, webassembly, model-context-protocol,
  bolt, claude-code, github-actions, vis-network
- **Video:** per [`VIDEO.md`](VIDEO.md)
- **Image gallery (the first one is the card in the gallery):** the live page with a
  lit path; the replay mid-way; `hindsight why` in a terminal; the measurement table.

## Story

### Inspiration

Agents now write a large share of our code, and `git blame` answers every question with
"the agent". The *why* behind each change lives in a chat session that is gone six weeks
later: why does this file exist, what was the agent told, which conversation produced
this commit, what did it cost, didn't we hit this error already?

While building this, I pasted a real GitHub token into the chat. What reached the
repository was `[REDACTED:GITHUB_TOKEN]`, and I can point at the exact prompt. That is
the kind of answer a repository should be able to give.

### What it does

Hindsight records every Claude Code session **live, through the repository's own
hooks**, into an **embedded Relate graph committed next to the code**. It connects what
the human asked (`Prompt`) to what the agent did (`ToolCall`, failed or not), to the
files it read and wrote (`File`), to the commits that shipped them (`Commit`, linked to
the exact tool call that ran `git commit`), to what it cost (`SPENT`, `USED` per
`Model`) and to what went wrong and what fixed it (`Episode`, with embeddings).

- **Live page, nothing to install:** the committed store loaded into Relate-WASM in
  your tab. Replay the build as a film (a chapter per session, a running bill, errors
  turning green when fixed), click a file and ask why it exists, run your own Cypher.
  `?repo=<owner>/<name>` opens the black box of any public repository that has one.
- `hindsight why <file>`: the prompts, tool calls and commits behind a file.
- `hindsight blame`: tokens and estimated USD per file, from the agent's own usage.
- `hindsight recall "<error>"`: vector search over past errors and what fixed them.
- `hindsight search "<words>"`: full-text search over the conversations, joined to the
  files and commits that came out of each.
- `hindsight link <a> <b>`: the shortest path between two files or commits.
- **The agent asks its own past:** `.mcp.json` serves the graph read-only over MCP, a
  digest is injected at every session start, and those self-queries are recorded too.
- `hindsight prdiff` and a GitHub Action: every pull request gets its provenance.
- `hindsight init`: a stdlib-only, fail-open recorder in any repository, one command.
- `hindsight scrub --check` and `hindsight offrecord`: the owner decides what is
  published.

### How it uses Relate

- **Mode: directory**, with the JSON snapshot codec. `graph/graph.json` is the product:
  readable, diffable in a pull request, cloned with every fork.
- **Why:** the history has to be versioned and reviewed with the code it explains. The
  same directory is opened embedded by the ingester, read-only and live by
  `relate serve` (MCP for the agent; Bolt and HTTP for people), and loaded into
  Relate-WASM by the live page.
- **What the graph models:** `Session`, `Prompt`, `ToolCall`, `File`, `Commit`, `Model`,
  `Episode`; `TRIGGERED`, `WROTE`, `READ`, `COMMITTED`, `CHANGED`, `YIELDED`, `SPENT`,
  `USED`, `RAISED_BY`, `FIXED_BY`, `SIMILAR_TO`.
- **Features used:** multi-hop Cypher, a vector index (`db.index.vector.queryNodes`,
  `vector.similarity.cosine`), a full-text index (`db.index.fulltext.queryNodes`),
  `shortestPath`, uniqueness constraints on every node key, read-only `live` opens,
  `relate serve` over MCP, Bolt and HTTP, the WebAssembly build.

### Does it change anything? (measured)

Thirteen provenance questions generated from the graph, put to the same headless agent
in two copies of the repository (`eval/RESULTS.md`, reproducible with `eval/run.py`):

| | correct | abstained | wrong |
| --- | --- | --- | --- |
| with Hindsight | 12/13 | 0 | 1 |
| without (recording removed from the tree and from git history) | 0/13 | 13 | 0 |

Without the recording the agent correctly says the repository cannot tell it. With it,
twelve are answered with evidence. One run per question, on Hindsight's own repository;
the caveats are in the file. In a first run the recording was removed only from the
working tree, and the agent read it out of git's objects on its own and scored 12/13:
the history is that easy for an agent to reach.

And what the agent *does* (`eval/behaviour/RESULTS.md`, a constructed project, three
runs per arm, the prompt never mentions Hindsight): when the next session needs
something that is in the code, the black box changes nothing (3/3 right with and
without, same number of steps). When it needs a rule the human gave in a past session
("converted the way finance accepts it, as we did for consulting"), it is 3/3 right
with the black box, which the agent queried on its own every time, and 0/3 without it.

### How I built it

Claude Code end to end, recorded by the tool itself: the committed `graph/` is the real
development history of the project. Relate embedded store (directory layout, JSON
snapshot codec, vector and full-text indexes, constraints), `relate serve` for MCP, Bolt
and HTTP, `@relate/relate-wasm` for the live page, a Python stdlib recorder, `relate-db`
for ingest and queries, vis-network for the drawing.

### Challenges

- Recording identically on macOS, Linux and Windows. On Windows the hooks run in Git
  Bash, where `python3` can be the Microsoft Store stub, and MCP servers are spawned
  outside any shell, where `sh` does not exist. A portable launcher, a file lock for
  concurrent hooks and an MCP entry that starts through `git` fixed them.
- Linking a commit to the exact tool call that made it, from hook timing and git's
  author date, and pruning commits that a history rewrite removed.
- Publishing a history safely: secrets, machine paths, account names and owner-defined
  private terms are scrubbed before touching disk, with a `--check` gate before a push.
- Embeddings with no model and no key: errors are embedded on a masked signature, so
  the same failure in another command or session is found again, on every clone.
- An honest control for the measurement: the recording had to be removed from git
  history too, not only from the working tree.

### Accomplishments

- The repository is its own dataset, and a second one was recorded on the hackathon's
  ideas list (`examples/relate-ideas/`).
- The whole tour, vector and full-text search included, runs in a browser tab.
- Costs reproduce Claude Code's own reported cost for a session to the cent.
- 47 tests; verified on a clean clone on Windows and macOS.

### What I learned

A graph that is committed gets treated like code: it is diffed, reviewed and cloned.
Relate's directory store with the JSON codec made that possible without a server, and
the same file served an embedded library, an MCP server and a WebAssembly build.

### What's next

Prompt embeddings ("which past conversation is like this one"), line-level attribution,
recorders for other coding agents, one Bolt endpoint over the graphs of many repositories.

### AI use (disclosure)

Built with Claude Code (Anthropic's Claude models) under the direction of a human
operator, and recorded by Hindsight itself: the sessions that wrote the code are the
committed dataset in `graph/`. The measurement and the second repository used headless
Claude Code sessions. The operator reviewed what was published.

## Judging-criteria map

| Criterion (weight on the hackathon page) | Evidence |
| --- | --- |
| **Relate and connected context (30)** | The main use case *is* a traversal: `Prompt → ToolCall → File ← Commit`, plus `COMMITTED`, `SPENT`, `USED`, `SIMILAR_TO`. Vector index, full-text index, `shortestPath` and constraints in one committed store; embedded, served (MCP, Bolt, HTTP) and in WebAssembly. Judges see the graph in one click on the live page, or run `make tour` (10 queries). |
| **Functionality and completeness (25)** | Record → redact → ingest (events, git, transcripts) → query → serve → self-query, end to end; 47 tests; verified on a clean clone on Windows and macOS; MCP starts from any shell. |
| **Usefulness (20)** | Reviewers ("why is this here?"), maintainers ("what fixed this last time?"), leads ("what did this module cost?") and the next agent session. Measured: 12/13 against 0/13. Shown on a second repository. `hindsight init` adds it in one command with zero runtime dependencies. |
| **Documentation and reproducibility (15)** | README in the official template (Use case, How it uses Relate, Setup and run, Where the data lives), for macOS, Linux and Windows, with and without make; `docs/SCHEMA.md`; no API key anywhere; `eval/run.py` reproduces the measurement. |
| **Creativity (10)** | The repo is its own live dataset and replays in the browser; the black box is code-reviewable JSON; a real token pasted mid-session was committed redacted; an agent answering from the graph is itself recorded in the graph. |

The official rules say the criteria are weighted equally, the page gives weights: the
entry is built to stand on all five.

## Checklist

- [x] Public GitHub repo, topics `relate` (required) and `relate-neo4j-hackathon`.
- [x] Relate store committed (`graph/graph.json` + `manifest.json`) and runnable.
- [x] README follows the official template and answers how and why Relate is used.
- [x] AI-use disclosure (README § AI use, and above).
- [x] Started inside the contest period (first commit 2026-11-14).
- [ ] Final `hindsight ingest` + `scrub --check` + commit + push.
- [x] GitHub Pages on (`main`, root) and the live page checked on the public URL.
- [ ] Demo video per `docs/VIDEO.md`, watchable without a login.
- [ ] Devpost form filled from this file; gallery images uploaded.
