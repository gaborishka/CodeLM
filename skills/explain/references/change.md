# Explaining a change

1. **Find the change.** Resolve the PR or task from the conversation. Read the status, the diff from the merge base, the code around it and the tests. Include staged, unstaged and relevant untracked files. Leave out unrelated edits. If there is only a patch, name it and say what context is missing. If there is no change, ask for one.
2. **Trace one real input** through the old code and the new code. Run the related tests, or say that you did not.
3. **Pick the questions.** What would the reviewer ask the author if the author were in the room? Usually: what went wrong for a user, why this way and not the obvious other way, and what still breaks. Answer three of them.
4. **Direct five to seven scenes.**
   - The visible effect for one user.
   - The old behavior, with `base:` lines.
   - The smallest change that explains the fix.
   - One rejected alternative or failure.
   - The test that proves it, or the gap.
5. For a large change, choose the one to three behaviors that would hurt most if wrong. Put the rest in `omits`. The renderer lists changed files that no scene quotes, and the page shows that count. A file quoted only in `checks` counts as not shown.

For behavior over time, such as a race, a retry, a queue or a timeout, use a `board` (see [pictures.md](pictures.md)) of the old behavior and then the new one, in the same groups. Use a `flow` (see [system.md](system.md)) only when a value now travels a different way.

**To run the old version,** unpack it beside the probe and never switch the viewer's branch: `mkdir WORK/old && git archive $(git merge-base main HEAD) | tar -x -C WORK/old`. One probe can import both copies and print a state for each. For a benchmark, measure both copies in the same run, take the fastest of several rounds because other programs only add time, and say on which machine and size.

**For a change that is merged or not checked out,** set `compare` to the commit before it and the commit itself: `"C^1..C"` for a merge or squash commit C. Run the probe on that commit with `RENDER capture run.json --commit C -- python3 probe.py`. The command then runs inside a clean copy of C in the work folder, and the viewer's branch stays as it is. The copy holds only files from Git, so link or install the dependencies there (`WORK/at-…`) if the probe needs them. A capture of the open branch is refused for such a story, because it shows other code.

**To capture a race or a timeout,** do not hope for it. Hold each side at the moment that matters with an event or a barrier, let them go in the order you want to show, and write down what each one did. Put a time limit on every wait. Say in `evidence` that the order was arranged. Stop what the probe started by its own process id, never by name, because a name may match other programs of the user.

Set `compare` to the base branch. For a checks entry, add an https `url` to those lines in the PR when one exists. Quote `evidence` as the command and its result.

When the old and the new code stand side by side and there is no diff, leave out `compare`, follow this page all the same, and say in the story where both versions are.

After a fix, make a new walkthrough of only what changed, one or two scenes long.
