# Demo video script (target: 115 seconds, hard limit 2:00)

No voice-over. On-screen text in English carries the story, over real recordings of the
published page and of a real terminal: animated text cards, a diagram, and the demo shown
in chapters with zoom-ins and captions. 1920x1080, 25 fps, dark theme, orange accent, no
audio track (most voters watch muted anyway). Every number on screen is real and
reproducible from the repo: take them from the final `hindsight ingest`, never type them.

The first seconds decide whether a voter keeps watching, so the video opens on the token,
not on the problem statement. The three differentiators get their own cards, because
judges compare against trace warehouses: **(1) provenance per repository, committed with
the code; (2) recorded live by hooks; (3) the agent queries its own past over MCP.** They
are marked ①②③ below.

| t | Scene | On screen |
| --- | --- | --- |
| 0–9s | **Hook.** Three lines enter one by one; then the live page, **The token that never got committed** clicked, one prompt lit, a zoom-in on `[REDACTED:GITHUB_TOKEN]` | "While an AI agent built this repo," / "I pasted a real GitHub token into the chat." / "This is what reached the repository." Caption: "The repo has a black box. You are looking at it." |
| 9–15s | **Title.** Big title, a line drawn under it, chips | "Hindsight" · "git blame tells you who. Hindsight tells you why, and what it cost." · chips: Relate · Cypher · MCP · WebAssembly |
| 15–27s | **How it works.** Animated diagram: `Prompt → ToolCall → File ← Commit`, with `Model` (`SPENT`, `USED`) and `Episode` (`RAISED_BY`, `FIXED_BY`); a pulse runs along the path; counters climb to the real totals | ② card: "Recorded live by the repo's own hooks." Counters: sessions, tool calls, commits, episodes |
| 27–41s | **01 Replay the build.** **▶ replay** on the live page: chapter card "Session 1 of N", the graph grows, the bill counts up, an error star turns from red to green | "The real history of this project, replayed in your browser." · "Relate on WebAssembly. Nothing installed." |
| 41–53s | **02 Why does this file exist?** Click a green file node; the path lights up: prompt → tool call → file → commit | "git blame says: the agent." · "This says why: this prompt, this edit, and the exact tool call that made this commit." · "One Cypher path." |
| 53–63s | **03 Seen before? What did it cost?** **Have we seen this error before?**, then **What did each file cost?** | "Errors carry vectors: the fix from another session comes back." · "Every file has a price, from the agent's own token usage: it matches the agent's bill to the cent." |
| 63–72s | **04 ① Committed with the code.** GitHub: `graph/graph.json` in the repo, then the provenance comment the Action left on a pull request | ① card: "Committed next to the code." · "A Relate directory store with the JSON codec: read in pull requests, cloned with every fork. No warehouse, no server." |
| 72–86s | **05 ③ The agent asks its own past.** Terminal: a new agent session in the repo, the `[hindsight]` digest, the question *"which session and tool call produced commit 939ffaf?"*, the `mcp__hindsight__read_cypher` call and the answer | ③ card: "The agent queries its own past over MCP." · "Relate's server, read-only, following new ingests live." · "And that question is now part of the history too." |
| 86–98s | **06 Does it matter?** `eval/RESULTS.md`: the table, then the behaviour result | "13 provenance questions. Same agent, two copies of the repo." · "With the black box: 12/13 right. Without it: 0/13." · "A rule the human gave in an earlier session: 3/3 with it, 0/3 without." |
| 98–107s | **07 Any repository.** The live page with `?repo=juan-luca/hindsight/examples/relate-ideas` (the header names the other repo), **Why does this file exist?**; then `hindsight init` in an empty repo | "Two commands put a black box in the hackathon's own ideas list." · "One command puts it in yours." |
| 107–115s | **Close.** The tagline small, the link big, the repo | "Ask a repository why it exists." · `juan-luca.github.io/hindsight` · `github.com/juan-luca/hindsight` · "Built on Relate." |

## How it is made

1. **Record the page:** Playwright drives the published page at 1280x720 and keeps a
   `.webm` per chapter: the URL hash opens each question (`?play` starts the replay,
   `#secret`, `#why`, `#seen` and `#cost` open straight on a question).
2. **Record the terminal:** the real commands, run after the final `ingest`, with their
   real output; the agent session for chapter 05 runs with the `hindsight` MCP server
   approved beforehand so no dialog interrupts.
3. **Compose:** an HTML timeline renders each frame (cards, diagram, chapter titles,
   zoom-ins, captions) over frames extracted from the recordings, and a headless Chrome
   captures it frame by frame into ffmpeg.
4. **Check before export:** a contact sheet (one frame every 2.5 s) is looked at in full:
   nothing cut off, every zoom on the right spot, no blank screen, nothing personal.

## Reproducible demo checklist (run right before recording)

```bash
.venv/bin/hindsight ingest            # Windows: .venv/Scripts/hindsight.exe ingest
.venv/bin/hindsight scrub --check     # must say: no personal data patterns left
.venv/bin/hindsight why hindsight/embed.py
make tour                             # or the for-loop in README › Setup and run, step 3
make view                             # the live page on http://localhost:8787/viewer/
```

- Record the browser on the published page (`https://juan-luca.github.io/hindsight/`), so
  the address bar shows the link voters will use.
- Nothing personal on screen: no other tabs, no notifications, a browser profile without
  bookmarks.

## Export

MP4 (H.264, yuv420p, `+faststart`), 1920x1080, ≤ 2:00, no audio. Upload as public or
unlisted to YouTube and paste the link in the Devpost form; the rules require that judges
can watch it without logging in. Pick the lit graph as the thumbnail, not a terminal.
