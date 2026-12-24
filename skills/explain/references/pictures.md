# Pictures of behavior

Put the exact code behind every picture in `detail`. A pane there may set `from` to a beat target, so clicking that part of the picture opens that pane.

## board

You say what is where at each moment. The player compares the moments and makes the motion: things slide between groups, tree nodes swap, bars grow, numbers count, code lines fold in and out.

```json
{"title":"Two workers, one job","board":{"run":"run.json","columns":["Queue","Workers",["Done","Failed"]],"wires":["Queue > Workers: claim","Workers > Done"]},
 "beats":[
  {"say":"One job waits, and two workers are free.","do":{"state":"start"}},
  {"say":"Both ask for it at once, and only one gets it.","target":"job 7",
   "do":[{"on":"Both ask","send":["Queue > Workers"],"label":"claim"},{"on":"only one","state":"claimed"}]}]}
```

A probe prints each state, one line for each group. `RENDER capture run.json -- python3 probe.py` records it (more in [system.md](system.md)):

```text
@@codelm claimed
Queue:
Workers !active: A=running, B=idle, job 7 !good
Done:
```

An entry is `name`, `name=note`, or `key|name=note`, then an optional ` !tone`. Entries are separated by a comma and a space. The same key in two states is the same thing, so it moves. Put what stays in the name and what changes in the note: `retry|B42 retry=added 10`. A `target` is the key, not the label. Groups that a state does not name stay as they are, and a group with nothing after the colon becomes empty. A text that contains a comma and a space needs other punctuation.

**board:** `columns` from left to right, up to 5. A list inside stacks up to 4 groups. `wires` are lasting arrows between groups or items. `"areas": {"Our server": ["API", "Database"]}` draws a labelled frame around neighbouring columns, such as a process or a network. A wire may lead to an area. `groups` gives a group another layout:

| Layout | Shows | An entry |
| --- | --- | --- |
| `column` (default), `row` | a list, a queue | `job 7=waiting` |
| `tree` | a heap or a hierarchy | `F<C` hangs F under C. Without `<` the order is a binary heap |
| `bars` | a comparison | `old=2601` |
| `lines` | growth, with `{"layout":"lines","x":["10","100"],"unit":"ms"}` | `old=30 280` |
| `number` | one big number that counts | `queries=101` |

`"time": true` makes each column a lane, such as two threads and a database. Each state line is then one moment, at most 10, and a lane may come back as often as it likes. `"upto": 3` shows the first three:

```text
@@codelm race
Ann: reads the seat as free
Bob: reads the seat as free !wait
Ann: pays $40
```

**do:** one step, or up to 8. `on` is a word of the sentence, and the step happens as it is spoken. Steps without `on` spread over the sentence. A step may hold:

- `state`, and `upto`.
- `send`: "A > B" between groups or items, with `label`, and `"lost": true` when it never arrives. Messages in one list leave together. Give each its own step to send them one by one.
- `focus`: a list of groups or items. The rest fades until the sentence ends.
- A change by hand: `"job 7": "Done"` moves it, `"job 7": "bad"` sets a tone, `"queries": 1` sets a number, `"job 7": "gone"` removes it, `"Queue": ["a", "b=2"]` fills a group, and `"job 7": {"label": "…", "note": "…"}` changes its text.

Tones: `active` look here, `good`, `bad`, `wait`, `dim`, `struck`. A move, value, text or verdict (`good`, `bad`, `struck`) set by hand, a `label` on a message and `lost` add “drawn by the agent” to the label on screen, until the next `state`. The other tones and `focus` only guide the eye. Print it from the probe instead whenever it can be printed.

**items** introduce things that no state prints:

- `{"in":"Code","at":"pay.py:4-9","mark":"seen(user)"}` is a code card, up to 14 lines. A later step `{"card":{"at":"base:pay.py:4-7"}}` turns it into other lines. `target` may then be any text that appears once in it.
- `{"in":"Page","image":"after.png","mark":[10,20,30,8]}` is a screenshot beside `story.json`. `mark` frames a part, in percent: left, top, width, height. A `label` becomes its caption. A later step `{"page":{"image":"new.png"}}` wipes the new one over it. When the captured command itself writes the PNG or JPEG next to `run.json`, the page says that it was captured. Otherwise it says that the screenshot is yours.
- `{"in":"Shape","draw":"M10 50L90 50"}` is one SVG path on a field of 100 by 100, for anything else.

Limits: 24 things at once, 9 beats. Labels hold 34 characters, group names 28 and notes 24, but short ones read better, and a board with little text is drawn larger. The widest label of every column counts, so with three or more columns stack groups and shorten names. Leave out groups that stay empty. `check` prints the board after each sentence as text, so read it there before you render.

Move one thing for each phrase, and point at the thing that the sentence names. Draw wires when the order of groups is not obvious.

Shapes that work: old and new in the same groups, one after the other. The parts first, then one message through them. A tree before and after one operation. A line chart, then the one number that explains it.

## Three ready pictures

Use real names and counts, or names from a test. Nothing compares these labels with the code, so say in the caption when a tag is only a symbol.

**link** shows whether two things agree. Beats target `left`, `right`, `swap` (the left tag changes) and `link` (the result appears, required). `result` is `match`, `broken` or `warning`. Labels hold 28 characters.

```json
{"title":"Which video did the critic see?","link":{"left":{"label":"Video file","name":"kettle-v2.mp4","tag":"Fingerprint A"},"right":{"label":"Review","name":"review-v2.md","tag":"Fingerprint A"},"swap":"Fingerprint B","result":"broken","note":"No match"},
 "beats":[{"target":"swap","say":"The file was replaced after the review."},{"target":"link","say":"So the review no longer counts."}]}
```

**funnel** shows how many items remain after each filter. Use 2 to 4 shrinking steps, starting at 200 or fewer. Beats target `1`, `2` and so on.

```json
{"title":"What is left to review?","funnel":[{"count":61,"label":"ready"},{"count":27,"label":"waiting"},{"count":5,"label":"reviewed"}],
 "beats":[{"target":"3","say":"Only five were ever reviewed."}]}
```

**tickets** shows a duplicate record, such as a receipt or credit. It holds three fields of up to eight characters. `resolved: true` crosses out the duplicate. Beats target `1` and `2`.

```json
{"title":"One payment. Two credits.","tickets":["B42","+10","points"],"resolved":false,
 "beats":[{"target":"1","say":"Here is the original credit."},{"target":"2","say":"The duplicate carries the very same ID."}]}
```

If none of them is honest for this case, use `at`.
