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

Use a `flow` (see [system.md](system.md)) only when a value now travels a different way.

Set `compare` to the base branch. For a checks entry, add an https `url` to those lines in the PR when one exists. Quote `evidence` as the command and its result.

After a fix, make a new walkthrough of only what changed, one or two scenes long.
