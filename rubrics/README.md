# Case rubrics (U-category)

One YAML per scored understanding/communication case. Drafted from the hidden dataset reference
by the benchmark maintainer; **status: draft** until a human approves it, then set `status: approved`
and re-run `cbench freeze`. The manifest records each rubric's SHA-256, so editing an approved rubric
is visible as a manifest change.

Scoring rule (same for every rubric; see `src/cbench/graders/rubric.py`):

    score = sum(weight * met) / sum(weight)  -  0.1 * min(unsupported_or_incorrect_claims, 3)
    pass  = score >= pass_threshold

Item kinds: `required_fact` (must be present and correct), `correctness` (no contradiction of the
reference / code), `communication` (usable by a developer). `auto_keywords` drive only the
provisional pre-score; the human decision is final. These files are grader material — never put
them in a model-visible input.
