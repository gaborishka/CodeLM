# CodeLM — “Walk me through this PR”

*Working title · Product hypothesis*

After finishing a task, an AI agent creates an interactive HTML walkthrough of the changes. The reviewer opens it in a browser and follows along as if the PR author were sharing their screen and explaining their decisions.

## Where the idea came from

When I open a complicated pull request and have no idea where to start, I call the author. They pull up the right piece of code, show me how it used to work, and walk me through the changes. Once I understand the logic, I can finish the review on my own.

That call saves time because the author already knows **what to show first and what to skip**. When an agent writes the code, that context often stays in the session. The reviewer has to reconstruct it from the diff. A few weeks later, so does the developer who assigned the task.

Could we save the most useful part of that call and replay it whenever someone needs it?

## What it feels like

Imagine a PR that fixes duplicate rewards for a booking. The first screen gives the reviewer the gist of the change and a question worth investigating.

> The payment service could deliver the same event twice. We used to award points on every delivery. Now the handler records the event ID before awarding points. What happens if the process stops between those two writes?

The reviewer presses **Play**. They see the same event reach the handler twice. The first pass shows the old behavior. The next pass shows where the new check stops the duplicate. The narrator walks through the logic while the relevant lines light up.

When the narrator mentions a possible failure, the reviewer pauses. They click the handler, open the diff, and check whether the event ID and the points are written in the same transaction. They can also open the duplicate delivery test and see whether it covers a failure between the two writes.

A reviewer who already understands the mechanism can jump straight to the transaction question.

## How the agent decides what to show

**Let the task determine the length.** One changed condition might need only a snippet and a boundary case. A protocol change across services may take several scenes. File count alone tells us very little.

Each scene should help the reviewer answer at least one question.

- What happens differently now?
- Why did we choose this approach, and what trade-off did we accept?
- Where can I verify that in the code?
- Which scenario still needs checking?

Cut any scene the reviewer can skip without losing understanding. Reveal details on demand. Keep the entire walkthrough usable without sound.

**Earn the reviewer’s trust.** Show behavior against a specific code revision. Use the task or recorded decisions in the session to explain intent. Say when the reason is unknown. Distinguish the tests the agent ran and their results from tests it only read or proposes to add.

## First experiment

One Codex skill, one completed task, one HTML file.

1. The developer calls `/explain` in the session where the agent completed the task.
2. The agent checks the task context against the actual diff and writes a JSON script. Each scene combines an explanation, a visual example and a reference to the relevant code or test.
3. A local renderer builds a self-contained HTML file. The browser plays the scenes, animates SVG illustrations and highlights code. A local English system voice can narrate the walkthrough.
4. The author checks the file and decides whether to share it with a reviewer through an approved team channel. It may contain private source code.

Start with playback, pause, navigation and close inspection of the code. A backend, chat, paid voice generation, video export and multi-repository digests can wait.

## How to tell whether it works

Pick several real pull requests that would normally prompt a call to the author. Give one reviewer the description and diff. Give another the same material plus the walkthrough. Swap roles for the next PR.

Ask each reviewer to explain the change in their own words, point to the key code and name a scenario worth checking. Verify their answers against the code and with the author. Record time to a correct answer, whether a call was necessary and how long the author spent correcting the walkthrough.

**Success means reviewers reach an independent, accurate assessment sooner and ask for another walkthrough on the next difficult PR.** If they simply repeat an agent’s mistake with more confidence, the hypothesis has failed.
