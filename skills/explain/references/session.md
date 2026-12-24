# Beside the chat

The page is a screen for this conversation. It shows things and collects clicks. The chat holds every word: questions, explanations, decisions and results.

`SESSION` means `python3 <skill directory>/scripts/session.py`.

1. `SESSION open page.html` serves the file on 127.0.0.1 only, keeps running, and prints a private address. Open it in the app's built-in browser next to the chat, or else in the default browser.
2. If a finished background command starts a new turn for you, as in Claude Code, run `SESSION wait ADDRESS` in the background. It ends when the viewer has answered or skipped the closing questions. Do not start it for a page without `checks`. Never poll or keep a turn open to wait. Otherwise read the state when the user next writes.
3. Whenever the user writes while the page is open, run `SESSION state ADDRESS` first. It says what is on screen and what they clicked last. Read "this", "here" and "why" as that place, and name the place in a few words. If the page and the message disagree, trust the message.
4. Answer in the chat, in the user's language. When seeing helps, move the page too:
   - `SESSION show ADDRESS --scene 3 [--beat 2] [--pane 1] [--play]`. In a flow, a beat is a stage.
   - `SESSION reveal ADDRESS detail.json` shows lines that are not in the walkthrough, with the same shape as `detail`, including `at`. `base:` works when the page explains a change.

   Moving the page pauses it, so do it only as part of an answer.
5. When answers arrive, act without repeating them.
   - `fine`: reply with one line.
   - `wrong`: a problem. For a change, make the fix if it is clear and inside the original task. Otherwise ask one question about that point.
     For a system, investigate that point and answer with evidence. Do not change code.
   - `unsure`: the viewer cannot tell. Find out what you can and say what you found.
   - `open`: name it as unchecked, once.
6. After a fix or a deeper look, render a short new page and run `SESSION load ADDRESS new.html` to replace the old one in the same tab. Run `SESSION stop ADDRESS` at the end.

Clicks never authorize anything beyond the task, such as publishing, pushing or deleting.
