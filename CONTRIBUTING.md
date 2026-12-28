# Contributing

## Set up

```console
uv sync
uv run python scripts/check.py
```

The browser sweep needs Node 22 or later:

```console
cd tests/ui
npm ci
npx playwright-core install chromium
uv run node sweep.mjs
```

The [online copy](docs/adr/0018-read-only-demo.md) is built from the application, so a new page or form needs a place in it. Build it and check it from the project folder:

```console
uv run python scripts/build_demo.py
node tests/ui/demo.mjs
```

## Rules that keep the project honest

1. **Synthetic data only.** Never commit real people, payers, policies or licensed code sets.
2. **Failing evidence first.** For a behavior change, add the case or test that fails without it.
3. **Do not tune on the held-out set.** Reports show its counts, never its cases. If you have read its cases, say so in the pull request.
4. **Do not edit registered thresholds.** Add a new version, register its hash and write a decision record.
5. **Numbers need denominators.** Write 113/120, and name the data set.
6. **Seeded labels are not human labels.** Never describe them as human, expert or ground truth.

## Where things go

| Change | Place | Also needed |
| --- | --- | --- |
| What happens to a case | `domain/routing.py` | New `RULES_VERSION`, a test, a decision record |
| A policy | `data/policies/` | New version, new hash in `manifest.json` |
| How the model reads | `prompts/` and `model.py` | New prompt version and candidate, never an edit |
| Test cases | `evals/dataset.py`, then `generate` | New data set version if existing cases change |
| A screen | `web/templates/` | The browser sweep, in both themes, and the check of the online copy |

## Pull requests

Keep each one to a single purpose. Explain what could go wrong, and how you know it does not. Use [Conventional Commits](https://www.conventionalcommits.org/) for titles, such as `fix: reject drafts that quote an expired clause`.
