# Pictures of behavior

Use one of these when it fits, and put the exact code in `detail`. In these scenes a pane may set `from` to a beat target, so clicking that part of the picture opens that pane. Use real names and counts, or names from a test. Nothing compares these labels with the code, so say in the caption when a tag is only a symbol.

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
