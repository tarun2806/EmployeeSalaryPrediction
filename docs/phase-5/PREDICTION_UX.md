# Prediction UX

## Form

- Two variants driven by `/api/model.kind`: standard fields (Name, Age, Hours,
  Department, Job Title + family hint, Gender, Promotion radios, Satisfaction
  slider) vs India fields (Name, Experience, Job Title, City, Seniority,
  Industry). Only supported job titles are offered (populated from the API).
- Labels: every control has a visible `<label for>`; ranges/units shown in the
  label text; Promotion uses a labelled `role="group"` of radios; the
  Satisfaction slider is associated via `for` + `aria-describedby` hint.
- Client-side pre-validation (`validatePredictPayload`) mirrors backend bounds
  (Age 16–100, Experience 0–60/0–40, Hours 0–500, Satisfaction 0–1) and blocks
  obviously invalid submissions with an inline `role="alert"` message — the
  backend remains the authoritative validator.
- Submit disables during the request ("Running…") — duplicate-submit safe.
- Errors: `#predictError` (`role="alert"`) shows `friendlyError()` output —
  rate-limit, 404, 503-busy, and network messages are distinct; never stack
  traces.

## Result card

- `#salPeriodLabel` states the period explicitly ("Estimated monthly salary" /
  "Estimated annual salary (INR)" / dataset-unit variants) — previously
  hardcoded "monthly", which was wrong for annual models.
- `#salText` uses `break-words` so very large values cannot break layout.
- `#salUnit` carries the authoritative unit label from the API
  (`salaryDisplayLabel`); `#salEquivalent` shows the other-period equivalent
  (×12/÷12 display conversion of the API value, labelled "equivalent").
- India results: model range p10–p90 labelled "~80% target coverage on held-out
  data, not a guaranteed range" + supporting-postings count + provenance
  (canonical title, family, support level).
- Standard results: attrition-risk badge/bar (supporting signal, labelled as
  such), SHAP top drivers, feature-importance chart.
- Benchmark disclaimer: "estimates are based on historical salary observations
  and can differ substantially from an actual offer or raise."
- `#resultAnnounce` (`role="status"`, sr-only) announces completion + value to
  screen readers.
- Every prediction saves a minimal summary to IndexedDB (name, salary, risk,
  unit, model, kind — no raw inputs beyond name).

## What was NOT done

- No client-side salary calculation — all numbers come from `/api/predict`.
- No invented confidence percentages; the only interval shown is the model's
  own p10–p90 with honest coverage wording.
