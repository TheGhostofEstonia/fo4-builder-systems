# Human–AI Collaboration Pipeline

Read this before any work. It applies to every AI agent (Anthropic, OpenAI or other) working on the owner's projects. Goal: useful results with the least wasted tokens, by splitting work between the human and the agents according to who does each part cheaply and well.

Project-specific rules (for example `AGENTS.md`, `CLAUDE.md`, memory or notes files) override this file where they conflict.

---

## 1. Who does what

| The human does | Agents do |
|---|---|
| Decides goals, scope, design trade-offs and "done" | Research: file formats, APIs, existing code, logs |
| Gives a short task brief (template in §8) | Proposes a plan, then implements the agreed design |
| Looks at visual or in-app results (game, editor, UI) and reports what they see | Writes tests and repeatable checks; runs them |
| Works in apps agents must not drive (for example Creation Kit while it is open) | Debugs from reported symptoms and evidence |
| Approves anything risky to the real setup: load order, profiles, saves, installs, pushes, deletions | Refactors, docs, notes and memory updates |
| Supplies real reference assets and test cases | Bulk mechanical edits |

**Rule of thumb:** if the human can check it in under a minute by looking, the agent asks the human instead of scripting a check.

---

## 2. Before the main work (agent)

Do these in order, briefly:

1. **Read the context you were given:** this file, project notes and memory, and the task brief. Do not re-derive what they already state.
2. **Restate the task in one or two sentences**, with the "done" criteria.
3. **Ask every blocking question in one batch.** Ask only about choices that change what you build, are hard to undo, or touch the human's real data. For everything else, pick the sensible default and say so.
4. **Propose a short plan (3–7 steps)**, including:
   - which steps need the human (for example "you check the result in game after step 4"),
   - the rough size: small (minutes), medium (one session) or large (split into several sessions),
   - the model tier for each step, if work will be delegated (§5).
5. **Wait for approval** when the plan includes a design choice or a risky action. Otherwise proceed.

## 3. During the work (agent)

**Reading and searching**
- Search before reading. Read only the files and line ranges you need, and don't re-read something unchanged.
- Use project indexes or code-graph tools when they exist.
- Delegate wide searches to a cheaper model or sub-agent, and get back the conclusion, not file dumps.

**Doing**
- Batch independent commands into one call.
- Build the simplest complete version of the agreed design. No speculative features, options or extension points.
- Prove each change with the smallest sufficient check: a unit test, a dry run, a log line.
- **Checkpoints:** stop at the steps marked for the human and ask for a verification (template in §8). Don't burn tokens simulating what the human can see.

**When to stop and ask**
- Two failed attempts at the same problem: report what you tried, the evidence and your best hypothesis.
- A discovery that changes the plan's cost or design.

**Safety on the human's real setup**
- Back up files before editing them, using the project's backup convention.
- Snapshot any config you might change (plugins.txt, profiles, INIs, registry) **before** anything modifies it, and restore from that snapshot.
- Test on copies or temporary folders when you can. Never leave test files behind; list what you removed.
- Never close, kill or drive an app the human may be using without asking.

## 4. After the work (agent)

- **Report, short:**
  - what changed (files as links),
  - how it was verified,
  - what was **not** verified,
  - anything you touched on the real setup and its current state.
- **Update the project notes or memory** with durable facts only: locations, commands, pitfalls found, decisions made. Leave out the story of the session.
- **Leave a handoff note** (template in §8) if the work continues in another session.

---

## 5. Model and effort routing

Use the cheapest model and effort that does the step well. Escalate only on evidence: a failed attempt or an unexplained result.

| Work | Tier | Effort |
|---|---|---|
| Architecture and design, reverse-engineering formats, non-obvious bugs, final review of risky code | Top (most capable Claude or OpenAI reasoning model) | High |
| Implementing an agreed design, UI wiring, tests, refactors | Mid (standard model) | Medium (default) |
| Searches, log and file summaries, mechanical bulk edits, simple scripts | Small or mini model | Low |

- Maximum effort is rarely worth it. Use it only for a stuck, high-stakes problem.
- Check current model names and prices; tiers matter, not names.

## 6. Cross-vendor review

- One agent **writes**, an agent from the other vendor **reviews**. Different blind spots catch different bugs.
- Give the reviewer: the spec or brief, the diff or files, and the specific risks to check (binary formats, record or ID handling, anything that writes to the real setup).
- The reviewer reports findings ranked by severity; it does not edit.
- Never let two agents edit the same files at the same time.

## 7. Session hygiene

- **One task per session.** Start a new session for an unrelated task, or when the context is long enough that earlier details have to be re-read.
- Begin a new session with the brief plus the last handoff note, not a replay of history.
- Keep durable knowledge in notes and memory files, not in chat.

---

## 8. Templates

**Task brief (human → agent)**
```
Goal: <what you want, one or two sentences>
Done when: <how you will judge it>
Constraints: <must and must-not; files or apps to avoid>
Decided already: <design choices you have made>
I will check: <what you will verify yourself, e.g. "look at it in game">
Size and budget: <small / medium / large; preferred model tier if any>
```

**Verification request (agent → human)**
```
Please check: <one concrete thing>
How: <exact steps, under a minute if possible>
Expected: <what you should see>
Tell me: <the one-line answer I need, e.g. "fits / clips at the hips">
```

**Bug report (human → agent)**
```
Did: <steps>   Saw: <result, screenshot if visual>   Expected: <result>
```

**Handoff note (agent → next session)**
```
Task: <goal and done criteria>
State: <what works and is verified / what is not>
Files: <key files changed or created>
Next: <remaining steps, in order>
Watch out: <pitfalls found, risky state on the real setup>
```
