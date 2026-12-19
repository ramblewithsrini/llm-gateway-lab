"""The gateway: one front door for every model call.

For each request:
 1. Injection check and blocked-topic check -> refuse.
 2. Redact PII from the prompt before any model sees it.
 3. Route by task to the cheapest model allowed for that task.
 4. Fall back to the next model if one fails.
 5. Enforce a daily budget cap per team.
 6. Redact PII from the answer too.
 7. Write an audit record for every request (redacted text only).
"""
import json
import time
import uuid
from datetime import date
from pathlib import Path

from . import policy
from .providers import ProviderError, StubProvider, estimate_tokens

ROUTES = {
    # task -> ordered list of providers to try (cheapest suitable first)
    "summarise": ["fast-model", "premium-model"],
    "classify": ["fast-model", "premium-model"],
    "draft": ["premium-model", "fast-model"],
    "reason": ["premium-model"],  # no downgrade for high-stakes reasoning
}


class Gateway:
    def __init__(self, providers=None, daily_budget_gbp=None, audit_path="audit/audit.jsonl",
                 prompt_versions=None):
        self.providers = providers or {
            "fast-model": StubProvider("fast-model", cost_in_per_1k=0.0002, cost_out_per_1k=0.001, quality="fast"),
            "premium-model": StubProvider("premium-model", cost_in_per_1k=0.003, cost_out_per_1k=0.015, quality="premium"),
        }
        self.daily_budget = daily_budget_gbp or {"default": 1.00}
        self.spend = {}  # (team, date) -> GBP
        self.audit_path = Path(audit_path)
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)
        self.prompt_versions = prompt_versions or {}

    def _audit(self, rec):
        with self.audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")

    def _budget_left(self, team):
        cap = self.daily_budget.get(team, self.daily_budget["default"])
        return cap - self.spend.get((team, date.today().isoformat()), 0.0)

    def handle(self, team, task, prompt, prompt_id=None):
        rid = str(uuid.uuid4())[:8]
        t0 = time.perf_counter()
        rec = {"id": rid, "team": team, "task": task, "prompt_id": prompt_id,
               "prompt_version": self.prompt_versions.get(prompt_id), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}

        def finish(status, **kw):
            rec.update(status=status, ms=round((time.perf_counter() - t0) * 1000, 1), **kw)
            self._audit(rec)
            return {"id": rid, "status": status, **kw}

        if task not in ROUTES:
            return finish("refused", reason=f"unknown task '{task}'")
        if policy.injection(prompt):
            return finish("refused", reason="prompt injection detected")
        topic = policy.blocked_topic(prompt)
        if topic:
            return finish("refused", reason=f"blocked topic: {topic}")

        clean_prompt, pii_in = policy.redact(prompt)
        rec.update(prompt_redacted=clean_prompt, pii_in=pii_in)

        est = estimate_tokens(clean_prompt) * 2
        tried, errors = [], []
        for name in ROUTES[task]:
            prov = self.providers[name]
            worst = (est * prov.cost_in_per_1k + est * prov.cost_out_per_1k) / 1000
            if worst > self._budget_left(team):
                errors.append(f"{name}: over budget")
                continue
            tried.append(name)
            try:
                answer = prov.complete(clean_prompt)
            except ProviderError as e:
                errors.append(f"{name}: {e}")
                continue
            clean_answer, pii_out = policy.redact(answer)
            cost = prov.cost(clean_prompt, answer)
            key = (team, date.today().isoformat())
            self.spend[key] = self.spend.get(key, 0.0) + cost
            return finish("ok", model=name, fallback=len(tried) > 1, answer=clean_answer,
                          pii_in=pii_in, pii_out=pii_out, cost_gbp=round(cost, 6),
                          tokens_in=estimate_tokens(clean_prompt), tokens_out=estimate_tokens(answer),
                          errors=errors)
        status = "over_budget" if errors and all("over budget" in e for e in errors) else "failed"
        return finish(status, reason="; ".join(errors))

    def spend_report(self):
        return {f"{t} {d}": round(v, 6) for (t, d), v in self.spend.items()}
