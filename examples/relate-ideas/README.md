# A black box in a repository Hindsight did not write

Hindsight's own repository is one dataset. This is a second one, on someone else's
code: a clone of [`jexp/relate-ideas`](https://github.com/jexp/relate-ideas) (at
`e32f3d8`), the hackathon's list of project ideas, which is itself a Relate
markdown vault.

What was done, start to finish, on 2026-11-15:

```bash
git clone https://github.com/jexp/relate-ideas && cd relate-ideas
hindsight init                      # recorder, hooks, .mcp.json, skill
claude -p "…add a new idea, Project/repo-black-box.md, in the vault's format…"
claude -p "…stage exactly those two files and commit them…"
hindsight ingest
```

Two real, headless Claude Code sessions (`claude-sonnet-5-5`). The first wrote the note
and the README line but was denied every `git` command by its permissions, so it
stopped and said so. The second committed. Nothing was pushed and no pull request was
opened: the commit `ad1a059` exists only in that local clone. What is committed here is
the black box those sessions left:

| Path | What it is |
| --- | --- |
| [`graph/graph.json`](graph/graph.json) | The Relate store (directory mode, JSON codec): 2 sessions, 2 prompts, 12 tool calls, 5 commits, 4 error episodes, 948 files |
| [`.hindsight/events/`](.hindsight/events/) | The raw recording of both sessions |
| [`.hindsight/usage/`](.hindsight/usage/) | Their cost and error summaries |

The vault's own content is not copied here: the graph holds paths, prompts, tool
calls and commit metadata, not file bodies.

## Ask it

```bash
relate query -d examples/relate-ideas/graph --markdown "
MATCH (p:Prompt)-[:TRIGGERED]->(t:ToolCall)-[:COMMITTED]->(c:Commit)
RETURN substring(p.text, 0, 60) AS asked, t.tool AS tool,
       substring(c.sha, 0, 7) AS commit, c.message AS message"
```

```
| asked                                                          | tool   | commit    | message                                           |
|----------------------------------------------------------------|--------|-----------|---------------------------------------------------|
| "The previous session wrote Project/repo-black-box.md and edi" | "Bash" | "ad1a059" | "docs: add repo black-box note and update README" |
```

The same questions as in the main README, run inside that clone:

```console
$ hindsight why Project/repo-black-box.md
● 2026-11-15 20:21 · session a87cf6c1 asked:
  "This repository is a vault of project ideas for Relate: one markdown file per idea under Project/, with YAML front matter that links it to categories, technolo…"
    ↳ Write at 2026-11-15 20:23
    agent: "I wrote both files, but I haven't committed them: the sandbox is asking for approval on every git command. …"
● commits that changed it:
  ad1a059  2026-11-15 20:24  Hindsight demo — docs: add repo black-box note and update README
● cost (estimate): 1,084 output tokens · $0.01 across 1 session(s)

$ hindsight recall "requires approval"
0.87  [open]  2026-11-15 23:23  Bash git config user.email → This command requires approval
0.66  [open]  2026-11-15 23:23  PowerShell git config user.email → This PowerShell command contains multiple operations. …

$ hindsight search "black box"
0.48  2026-11-15 20:23 · session ec866ef6 asked:
      "The previous session wrote Project/repo-black-box.md and edited README.md but could not commit. Sta…"
      ⇒ committed ad1a059
0.36  2026-11-15 20:21 · session a87cf6c1 asked:
      "This repository is a vault of project ideas for Relate: one markdown file per idea under Project/, …"
      ↳ wrote Project/repo-black-box.md, README.md
```

The four error episodes are the permission denials of the first session, still `open`:
the next agent that hits "requires approval" in that repository finds them with
`recall`, along with the session that got past them.
