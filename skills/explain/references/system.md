# Explaining a system

Follow one real value through the code. The viewer sees that value change on one sheet, stage by stage, and learns who changes it. A map of folders does not teach this.

1. **Look in the library first:** `RENDER library`. If a saved walkthrough still matches, open it. If a few excerpts changed, copy its `.json` and `.run.json`, fix those scenes and render again. Capture again first if the page has a flow and the code it runs may have changed. The old probe is in the run file, under `probe.text`.
2. **Read one path,** about a dozen files: the entry point, one test, and the functions between them. Read documentation last, as claims to check. A disagreement becomes a check of kind `docs`.
3. **Say one line in the chat:** the example you will follow, the stages, and what you leave out. Then continue. Stop and ask only if running the code could reach a network, money, or shared data.
4. **Write a probe** in the work folder. It runs the project's own code on a small fixture and prints the value between stages. The surest way is to wrap the functions so that they record what goes in and out, and then call the public entry point once. Never copy their logic into the probe, and never use customer data.

   ```python
   print("@@codelm Parse")      # A marker line names the state. Any language can print it.
   print(render_rows(tree))     # Then the state, as short readable text.
   ```
   `RENDER capture WORK/run.json -- env PYTHONPATH=. python3 WORK/probe.py`

   `WORK` is the folder with `story.json`. No shell is involved, so set variables with `env`. A capture is refused if the command fails, and goes stale when a file that a stage quotes changes. `check` lists other changed files. Capture again if the probe uses them.
   For a server, start it in a thread inside the probe on this computer only, wrap its handler, call it as a client and stop it. That is not a network.
   Print parts that add up to the total on screen, and count from one, as people do.
5. **Write the flow,** then one to three scenes on "why this way" or "what breaks", then the recap. When the parts matter more than one value, open with a `board` of the parts and send a message through them (see [pictures.md](pictures.md)).
6. **Return to SKILL.md** for check, render and delivery.

## The flow scene

```json
{"title":"Follow one order","flow":{"run":"run.json","follow":"tea","stages":[
  {"name":"Parse","does":"Lines become rows","at":"shop/parse.py:4-9","say":"Each line of the order becomes a row."},
  {"name":"Merge","does":"Duplicates join","at":"shop/cart.py:12-20","mark":"found.get(name, 0)","look":"tree","target":"tea 3","say":"Two teas become one row, so the discount sees three."},
  {"name":"Send","does":"Payment goes out","at":"shop/pay.py:30-41","text":"charge\n  tea 21","say":"I did not run this step. It needs a payment account."}]}}
```

- One flow per story, 3 to 9 stages, one sentence each. No `beats` or `detail`. A stage may carry `why`.
- `follow` is the value the viewer tracks, 2 to 36 characters, visible in every stage. Set it again on a stage where the value takes a new form. If the form changes completely, print a stable label in every state, such as `part 1` or an order ID, and follow that.
- `target` is the one thing that changed in this stage. It must be new. Without it the cursor points at the followed value.
- `at` is the code that did it, up to 20 lines, and `mark` lights up part of it. It appears behind a click.
- The state comes from the capture section with the stage's name. Use `state` for another section and `rows` ("1-4,9") to choose lines.
- The picture holds **10 rows of 40 columns**. Longer rows are cut around the target, and the full value stays behind a click. Print small states: this is what makes a flow readable.
- `look` is `text` or `tree`. A tree uses two spaces per level.
- `text` replaces the capture for a stage that you could not run. At most half the stages may use it.
- Every stage must change the picture. Merge stages that change nothing.

Name the stages with words the project uses, up to 12 characters. `does` is up to six plain words and 36 characters.

## The recap

`{"title":"Where to look","recap":true,"beats":[{"target":"2","say":"If a count is wrong, start with Merge."}]}`

It lists the stages with their files. Use it to say where to start when something breaks, not to repeat the story.

## Without Git

Replace `at` with `source` and exact `code`, and write `revision` and `evidence` yourself. Such a story counts as a change unless you add `"system": true`. A `flow` needs Git.
