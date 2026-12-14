# Visão Doca

Shared instructions for Codex and Claude Code. `CLAUDE.md` imports this file. The first four sections adapt the [engineering guidelines Renan selected](https://github.com/forrestchang/andrej-karpathy-skills/blob/main/CLAUDE.md) to this project.

Build a local CPU application that reports **what happened, at which dock, when it started and ended, and how strong the evidence is**. A reviewer must be able to find the same event at the same time in the annotated video and the JSON.

## 1. Think before coding

- Read the issue, its acceptance criteria and the affected code. State the assumption most likely to change the outcome.
- Separate direct observations, rule-based decisions and open product questions. A stationary person may be working. An obstructed doorway may hide a transfer.
- If two interpretations change the product, present the alternatives and a recommendation to Renan. Continue work that is independent of that choice.
- Match the plan to the task. For a small change, name the change and how to check it.

## 2. Prefer a simple, measurable solution

- Start with a reproducible local test. Add a model, service or dependency only to address a demonstrated limitation. Measure CPU cost.
- Keep visual observations, time-based rules and rendering separate. Changing the alert policy must preserve measured presence intervals.
- Calibrate geometry per camera. Never infer the answer from a filename, camera ID, known timestamp or human annotation.
- Explain results per case. Record missed events, false alerts and untested conditions. Three selected clips cannot establish accuracy on new cameras.

## 3. Keep changes focused

- Tie every changed file to the task. Follow local conventions, preserve other sessions' changes and remove leftovers introduced by your work.
- Report unrelated problems separately. Agree on output changes before changing producers or consumers.
- Split work that touches both processing and the graphical interface into separate tasks.

## 4. Define success and verify it

Choose observable evidence for each step. For a bug fix, reproduce the failure before changing behavior. Run the focused check and the local suite. Report commands, results, limitations and anything left unverified.

| Change | Evidence |
| --- | --- |
| Environment check | Report both tool versions when available. Remove one from a test environment and verify a useful error and a nonzero exit code. |
| Dwell time | The same synthetic visit at 10 and 30 frames per second yields the same duration within the stated sampling tolerance. |
| Idle dock | Compare a load crossing the threshold, parallel foot traffic, a short pause and an obstructed view. Count false alerts. |
| Playback | Check the video, event details and uncertainty at the same instant. Include a clip with no events. |

Synthetic tests establish how the tested logic behaves. Assess visual performance separately against an independently recorded human reference.

## The project

### Invariants

- **Time.** Use frame presentation timestamps in seconds from the start. Distinguish observed onset from alert confirmation. Flag recording boundaries and observation gaps.
- **Dock state.** Distinguish closed, open with a vehicle and open without a vehicle. Account for inconclusive intervals separately. A parked vehicle alone does not establish a transfer.
- **People.** Use temporary track IDs. Measure presence by zone separately from the decision to alert.
- **Interactions.** Describe visible behavior near the opening or the base of a closed door and explain why it warrants review. Never infer identity, intent or theft.
- **Confidence.** State which signals support each event. Identify heuristic estimates and preserve their meaning in both the video and the JSON.

### Privacy

Process customer footage on the local machine. Keep real media, extracted frames, individual annotations, internal documents, private links and secrets out of Git, Linear, shared logs and external AI tools. This includes screenshots of the interface. Use synthetic media in tests and shareable examples. Renan reviews the real footage locally.

Inspect `git status --short` and `git diff --cached` before committing. Before pushing, inspect every commit on the branch for private material. Follow the agreed retention policy for local copies when the work ends.

### How we work

- **Workspace.** Coordinate from the primary checkout of `visao-doca`. Keep local plans under the ignored `privado/` directory there. Keep customer files outside the checkout. Use the task worktree for implementation and independent review.
- **Codex sessions.** In Orca, launch new Codex worktrees and review tabs with `--model gpt-6.3-astra --effort max`. Check the active model before assigning the task.
- **Renan** owns scope, architecture, ambiguous business rules, visual direction and approval of each merge. Ask before deploying, using a paid service or contacting others.
- **Atenas** coordinates in Orca, writes the specification, checks the diff, pushes the branch, opens the draft PR and updates Linear.
- **Nefesto** implements, tests and reports. Use Codex for Python, computer vision and backend work. Wait for Atenas to approve the plan. Use Claude Code for all frontend work, with plan mode, Renan's approval in the terminal and the `frontend-design` skill. Show visual alternatives when a design decision is open.
- **Argos** reviews the exact commit in a fresh session on the same worktree using the same agent type. Run tests independently. For frontend work, check desktop and mobile in a browser. Conclude with **Validado**, **Precisa corrigir** or **Bloqueado**.

Use one worktree and one PR per task. Branch from `develop` as `<type>/MAI-<number>-<description>`. Isolate test data, outputs and ports. Run one resource-intensive job at a time on the machine. Fixes get new commits and another review. Squash into `develop` only with Renan's explicit approval for that PR and the reviewed commit. Reserve `main` for releases that Renan approves separately.

Write this guide in English. Use Brazilian Portuguese for user-facing messages, the CLI, project documentation and commit messages. Write commits as a short statement in the present tense. See the README for commands supported by the current version. The local `fluxo-da-equipe` skill and `visao-doca-equipe` role files describe coordination on Renan's machine. The application must run independently of those resources.
