# LLM gateway lab: one governed front door for every model call (built 19 Dec 2026)

Every request to a large language model passes through one gateway that applies the
business's rules before and after the model: safety, privacy, cost and audit.

Models are simulated (free, offline) so it runs anywhere and in CI. A real AWS Bedrock
adapter is included (`BedrockProvider`) but not switched on: live use needs Srini's go-ahead.

## What it does
| Control | Where | Behaviour |
|---|---|---|
| Routing | `gateway/core.py` ROUTES | Cheapest suitable model per task; high-stakes reasoning never downgraded |
| Fallback | `core.py` | If a model fails, the next one answers; all-down fails cleanly |
| Budget cap | `core.py` | Daily spend cap per team; requests that would exceed it are refused |
| PII redaction | `gateway/policy.py` | Emails, UK phones, card numbers (Luhn-checked), NI numbers, sort codes removed from prompts AND answers |
| Prompt injection | `policy.py` | Override and secret-extraction attempts refused before any model is called |
| Blocked topics | `policy.py` | e.g. investment advice, medical diagnosis refused |
| Prompt versions | `prompts/prompts.json` | Versioned templates with changelog; version stamped on every audit record |
| Audit log | `audit/audit.jsonl` | Every request: id, team, task, prompt version, model, tokens, cost, status, latency; redacted text only |
| Eval gate | `gateway/evals.py`, `evals/eval_set.json` | 13 behaviour checks; any failure blocks the release in CI |

## Results from the run (19 Dec 2026)
- 13/13 evals pass; 6/6 control tests pass.
- The checks caught two real gaps: NI numbers in HMRC's example format were not redacted, and the card rule swallowed the space after a card number. Both fixed, each now has its own check.
- Demo: routine triage went to the cheap model; card number and email stripped before the model saw them;
  injection and investment-advice requests refused without any model call; with the fast model down,
  the premium model answered automatically; a pilot team over its daily cap was refused; every call audited.

## Run it
```
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m gateway.demo
.venv\Scripts\python -m gateway.evals
.venv\Scripts\python -m pytest -q
```

## Next (needs Srini's go-ahead; small cost)
Switch providers to Bedrock (Claude + a cheaper model) and run the same eval gate against live models.
