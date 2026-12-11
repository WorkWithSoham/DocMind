# eval: measuring DocMind

Every retrieval or prompt change is judged by numbers from this harness, recorded before
and after in `docs/experiments.md`. Without it, "hybrid search is better" is a guess.

```bash
cd eval
uv run python -m docmind_eval.corpus download            # fetch + hash-check the 4 PDFs
API_URL=http://api-service:8080 \
  uv run python -m docmind_eval.corpus ingest            # upload through the real pipeline
uv run python -m docmind_eval.golden check               # validate golden.jsonl
uv run python -m docmind_eval.run --label baseline       # recall@k + MRR -> results/
```

Needs Postgres and LM Studio (it embeds the questions). It doesn't need api-service or
rag-service running: it imports the real retriever in-process, so a new retriever can be
measured before it's deployed. (`ingest` does use the API, so the chunks come from the real worker.)

## Corpus

`corpus.json` pins four public documents by SHA-256, chosen for different shapes:

| slug | pages | chunks @500 | shape |
|---|---|---|---|
| `rag-paper` | 19 | 40 | research paper |
| `nist-ai-rmf` | 48 | 47 | framework / policy vocabulary |
| `irs-pub-463` | 62 | 154 | rules with exact amounts, tables |
| `rfc-9457` | 16 | 19 | technical spec |

## Writing the golden set (`golden.jsonl`)

One JSON object per line:

```json
{"id": "irs-01", "question": "...", "doc": "irs-pub-463", "pages": [1, 20, 34],
 "answer": "70 cents ($0.70) per mile.", "tags": ["exact-term", "numeric"]}
{"id": "nist-u1", "question": "...", "answerable": false, "tags": ["unanswerable"]}
```

Find pages with the helper. **Use its page numbers, not the ones printed on the page.**
Citations use the PDF's file position, and IRS Pub 463's printed numbers are offset:

```bash
uv run python -m docmind_eval.pages find "standard mileage rate" --doc irs-pub-463
uv run python -m docmind_eval.pages show irs-pub-463 20
```

Aim for about 20 rows, and make them hard enough that the numbers mean something:

- **Spread them out.** A few questions per document; IRS deserves the most (it's the haystack).
- **Ask as a user would, not by copying the sentence.** A question that repeats the page word for word
  tests string matching. Mix in:
  - `exact-term`: names, numbers, field names ("Form 2106", "detail member"). Vector search is weak at these, and hybrid search should fix them (2.2).
  - `paraphrase`: different words, same meaning ("leaves out" vs "not present"). Keyword search is weak at these.
  - `multi-page` / `table`: evidence that is spread across pages or sits in a table.
- **List every page that answers it.** The answer may repeat (summary + chapter). Any listed page counts as a hit, so missing one unfairly marks a correct retrieval as a miss.
- **Skip the table of contents and index.** They mention terms but answer nothing (the index's
  "1, 20, 44" are printed page numbers).
- **2–3 unanswerable questions** near the corpus's topics ("What was NIST's budget...?"). Search the corpus with `find` first to be sure the answer really isn't there.
  These test "say you don't know", once answers are evaluated.
- **Freeze it once the baseline is recorded.** Editing questions after seeing scores lets you, unconsciously, tune the test to the system.
  If a label is genuinely wrong, fix it and re-run *every* recorded config.

## Metrics

`docmind_eval/metrics.py` has the definitions (recall@k as a per-question hit rate, and MRR);
`tests/test_metrics.py` is the spec.
