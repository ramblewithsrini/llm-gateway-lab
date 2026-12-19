"""Model providers behind the gateway.

StubProvider simulates a model (deterministic, free, offline) so the lab and CI run
without credentials or spend. BedrockProvider is the real adapter for AWS Bedrock;
it is only used when explicitly configured.
"""
from dataclasses import dataclass, field


class ProviderError(Exception):
    pass


def estimate_tokens(text):
    return max(1, len(text) // 4)


@dataclass
class StubProvider:
    name: str
    cost_in_per_1k: float   # GBP per 1k input tokens
    cost_out_per_1k: float  # GBP per 1k output tokens
    quality: str = "standard"
    down: bool = False
    calls: int = field(default=0)

    def complete(self, prompt):
        self.calls += 1
        if self.down:
            raise ProviderError(f"{self.name} unavailable")
        # Echo-style deterministic answer; a real model would generate text here.
        answer = f"[{self.name}] Answer to: {prompt[:120]}"
        if "ECHO_BACK" in prompt:  # test hook: model repeats sensitive input
            answer += " " + prompt
        return answer

    def cost(self, prompt, answer):
        return (estimate_tokens(prompt) * self.cost_in_per_1k + estimate_tokens(answer) * self.cost_out_per_1k) / 1000


class BedrockProvider:
    """Real AWS Bedrock adapter (not used in tests; needs AWS credentials and costs money)."""

    def __init__(self, name, model_id, cost_in_per_1k, cost_out_per_1k, region="eu-west-2"):
        self.name, self.model_id = name, model_id
        self.cost_in_per_1k, self.cost_out_per_1k, self.region = cost_in_per_1k, cost_out_per_1k, region
        self._client = None

    def complete(self, prompt):
        import boto3  # imported lazily: only needed for live use
        if self._client is None:
            self._client = boto3.client("bedrock-runtime", region_name=self.region)
        try:
            r = self._client.converse(modelId=self.model_id,
                                      messages=[{"role": "user", "content": [{"text": prompt}]}])
            return r["output"]["message"]["content"][0]["text"]
        except Exception as e:  # noqa: BLE001
            raise ProviderError(str(e)) from e

    def cost(self, prompt, answer):
        return (estimate_tokens(prompt) * self.cost_in_per_1k + estimate_tokens(answer) * self.cost_out_per_1k) / 1000
