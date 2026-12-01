# Pitch-analysis and investor-question handoff

Athulya's scope ends at a validated pitch representation and one selected question.
Shreya owns answer collection, the scored answer rubric, evaluation feedback, and
complete/partial/off-topic answer fixtures. No answer evaluator is implemented here.

## Run and verify without credentials

From the repository root:

```sh
uv venv backend/.venv
uv pip install --python backend/.venv/bin/python -r backend/requirements-dev.txt
cd backend
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/uvicorn main:app --reload --port 8000
```

In another terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173/demo. The initial example deliberately includes three
invalid candidates. Paste a new transcript and select Analyze transcript for
rule-based extraction. Both paths work without MongoDB, Gemini, or storage.
`npm run build` checks TypeScript and bundles the app.

## Partner integration contract (version 1)

`POST /api/rehearsal/transcript` accepts `{"transcript": "..."}` (1–20,000
characters, nonblank). It extracts exact sentences using code-owned topic rules.
`GET /api/demo/investor-question` replays the synthetic fixture, including rejected
claims. `GET /api/investor-question/{session_id}` validates candidate claims from
a stored video analysis (that route requires the existing MongoDB setup).

All return the same question object:

- `schema_version`: `1`.
- `topic`, `topic_label`, `question`: selected criterion and standard question.
- `selection_reason`: why the question was chosen.
- `coverage`: six ordered entries with `topic`, `label`, `status`
  (`detected` or `not_detected`), and verbatim `evidence` strings.
- `missing_topics`: ordered topics without accepted claims.
- `validated_claims`: `{topic, text, evidence}` objects. Text must be a contiguous
  excerpt of evidence; evidence must occur exactly in the transcript.
- `rejected_claims`: input candidate `index` (zero-based) and rejection `reason`.
- Transcript and demo routes also return `transcript`.

Pass the transcript, selected question/topic, and validated claims to the answer
workflow. Treat the answer as new evidence; never overwrite original pitch claims
with information from the user's answer. The transcript endpoint is stateless:
keep its response in frontend state when adding answer submission. Video sessions
continue using their existing IDs. The demo component is
`frontend/src/pages/DemoPage.tsx`; HTTP types live in `frontend/src/api.ts`.

## Policy and expected results

Priority: problem → solution → target market → business model → traction →
competition. Select the first topic without accepted evidence; when all six are
detected, probe competition. Questions are fixed templates that introduce no
pitch-specific figures. Models propose excerpts; code checks shape, topic,
exact citations, numeric tokens, extractive text, and lexical topic support.

The StudySpot fixture must select business model and reject candidate indices
4, 5, 6. A full six-topic pitch must have no missing topics and select competition.
Tests also cover malformed candidates, invented prose, swapped numbers, invalid
HTTP inputs, and legacy sessions without transcripts. Expected values are manually
specified, independent of model judgment.

## Provenance and limitations

Upstream base: `3d08be5b849b8c8fe230c8ebdae87c4d61bd0e4f`, tagged
`pitch-perfect-base`. Original MIT license retained. Commit `d135a4e` was already
present at the start of this work; subsequent commits extend that implementation.
Use `git diff pitch-perfect-base..HEAD` to inspect the project contribution.

`backend/fixtures/pitch_missing_revenue.json` is hand-authored, model-shaped test
data, not a recorded Gemini call. No live Gemini call was made during this work.
Before describing the video workflow as reproduced or its output as recorded,
run it with an authorized key and save a reviewed, nonprivate response as a
fixture with the model name, source input, and capture date. Never commit keys.
Store real keys only in SOPS-encrypted files under `secrets/`; run the backend
through `with-secrets FILE... -- COMMAND` with GEMINI_API_KEY exported by that
wrapper. Do not put real keys in `.env`.

Exact quotation establishes transcript provenance, not real-world truth. The
model-produced transcript itself may be wrong. Keyword coverage may miss synonyms
or detect negated mentions ("we have no revenue model"); `not_detected` is not
proof of absence, and `detected` is not a quality score. Extractive validation
rejects paraphrases intentionally. Human review is required for semantic coverage.
Live video still needs Gemini plus MongoDB and may incur upstream API failures.
Inherited frontend dependency audit findings remain outside this feature's scope.
