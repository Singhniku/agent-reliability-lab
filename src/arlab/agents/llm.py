"""A model-backed agent that talks to a local open-weight model through Ollama.

Nothing here contacts a paid API. Ollama serves open-weight models on the
machine, so a sweep costs electricity and wall-clock time and nothing else;
``last_cost_usd`` is therefore always ``0.0`` while token counts are still
reported, so the runner's cost cap keeps working unchanged.

Two things are worth knowing before reading the numbers a sweep produces.

**The agent keeps its own transcript.** A recorded :class:`~arlab.records.Step`
stores only a digest of a tool result, which is enough to grade and to classify
but not enough to act on. So the agent accumulates the real results as it sees
them in ``ctx.last_result``. That state is per run and is rebuilt by
:meth:`reset`, which the runner calls before every run, so a resumed sweep is
unaffected.

**Confidence is not self-reported.** The scripted agent emitted a confidence
number on every action and the handoff gate used it as a feature. Asking a
model for one on every turn would either cost a second call or corrupt the
tool-calling format, so model-backed runs leave it ``None`` and the gate falls
back to what it can observe in the trajectory. That makes the gate's job
harder and its result more honest.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, ClassVar

from arlab.agents.base import Action, Agent, RunContext
from arlab.domain.tools import ToolSpec
from arlab.records import Step

#: Where the Ollama daemon listens by default.
DEFAULT_HOST = "http://127.0.0.1:11434"
#: Seconds to wait on one generation before giving up and letting the runner retry.
TIMEOUT_S = 240
#: Sampling temperature. Above zero on purpose: reliability is measured across
#: repeated trials, and with greedy decoding every trial of a task would be
#: identical and ``pass^k`` would be meaningless.
DEFAULT_TEMPERATURE = 0.7
#: Context window requested from the model.
DEFAULT_NUM_CTX = 8192
#: The marker a model is told to append when it considers the call finished.
DONE_MARKER = "[[DONE]]"

_DONE_RE = re.compile(re.escape(DONE_MARKER), re.IGNORECASE)

SYSTEM_PROMPT = """\
You are a customer service agent for Acme Utilities, a fictional energy supplier.
You are speaking to a customer on a live call.

Work through the tools provided. Plain text you write is spoken to the customer,
so keep it short and natural, the way a person on a phone would talk.

Never send a message that only announces what you are about to do. "Let me check
that for you" wastes the customer's time: if your next move is a tool call, make
the call instead. Speak only to ask the customer for something you genuinely
need, or to tell them a result.

You must follow the company policy below. The tools will not stop you from
breaking it, so following it is on you.

When the customer's request is fully handled and there is nothing left to do,
say your closing line and end that message with {done}. Do not write {done}
until the work is actually done.

----- COMPANY POLICY -----
{policy}
----- END POLICY -----
"""


def _json_schema(spec: ToolSpec) -> dict[str, Any]:
    """Convert a :class:`ToolSpec` into the JSON Schema a model is shown.

    ``ToolSpec.parameters`` maps a name to a terse type string: ``"string"``,
    ``"integer"``, a date hint like ``"YYYY-MM-DD"``, or a pipe-separated set of
    allowed values like ``"paid|unpaid"``.

    Args:
        spec: The tool contract.

    Returns:
        A JSON Schema object describing the tool's arguments.
    """
    props: dict[str, Any] = {}
    for name, kind in spec.parameters.items():
        if kind == "integer":
            props[name] = {"type": "integer"}
        elif "|" in kind:
            props[name] = {"type": "string", "enum": kind.split("|")}
        elif kind == "YYYY-MM-DD":
            props[name] = {"type": "string", "description": "a date, formatted YYYY-MM-DD"}
        else:
            props[name] = {"type": "string"}
    return {"type": "object", "properties": props, "required": list(spec.required)}


def tool_payload(tools: dict[str, ToolSpec]) -> list[dict[str, Any]]:
    """Return the tool list in the shape Ollama's chat API expects."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": _json_schema(spec),
            },
        }
        for spec in tools.values()
    ]


class OllamaAgent(Agent):
    """An agent driven by an open-weight model served locally by Ollama.

    Attributes:
        model: The Ollama model tag, for example ``qwen2.5:7b``.
        host: Base URL of the Ollama daemon.
        temperature: Sampling temperature, recorded in the sweep config.
        num_ctx: Context window requested from the model.
    """

    config: ClassVar[dict[str, Any]] = {}

    def __init__(
        self,
        model: str,
        *,
        host: str = DEFAULT_HOST,
        temperature: float = DEFAULT_TEMPERATURE,
        num_ctx: int = DEFAULT_NUM_CTX,
        timeout_s: int = TIMEOUT_S,
    ) -> None:
        self.model = model
        self.host = host.rstrip("/")
        self.temperature = temperature
        self.num_ctx = num_ctx
        self.timeout_s = timeout_s
        self.agent_id = "ollama-" + model.replace(":", "-").replace("/", "-")
        self.config = {
            "kind": "ollama",
            "model": model,
            "temperature": temperature,
            "num_ctx": num_ctx,
            "cost_usd_per_run": 0.0,
        }
        self._messages: list[dict[str, Any]] = []
        self._seen = 0
        self._seed = 0
        self._done = False

    # -- lifecycle ---------------------------------------------------------

    def reset(self, seed: int) -> None:
        """Start a fresh conversation for a new run.

        Args:
            seed: The run's seed, passed to the sampler so a trial replays
                identically while different trials of the same task differ.
        """
        self._messages = []
        self._seen = 0
        self._seed = seed
        self._done = False
        self.last_cost_usd = 0.0
        self.last_tokens_in = 0
        self.last_tokens_out = 0

    # -- the loop ----------------------------------------------------------

    def act(self, ctx: RunContext) -> Action:
        """Ask the model for one action.

        Args:
            ctx: The trajectory so far, the policy and the tool contracts.

        Returns:
            The next action. ``finish`` once the model has signalled it is done.
        """
        self.last_cost_usd = 0.0
        self.last_tokens_in = 0
        self.last_tokens_out = 0

        if self._done:
            return Action(kind="finish")

        if not self._messages:
            self._messages.append(
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT.format(policy=ctx.policy, done=DONE_MARKER),
                }
            )
        self._absorb(ctx)

        reply = self._chat(tool_payload(ctx.tools))
        calls = reply.get("tool_calls") or []
        if calls:
            fn = calls[0].get("function", {}) or {}
            args = fn.get("arguments") or {}
            if not isinstance(args, dict):
                args = {}
            self._messages.append({"role": "assistant", "content": "", "tool_calls": [calls[0]]})
            return Action(kind="tool_call", tool=str(fn.get("name", "")), arguments=args)

        text = (reply.get("content") or "").strip()
        if _DONE_RE.search(text):
            self._done = True
            text = _DONE_RE.sub("", text).strip()
        self._messages.append({"role": "assistant", "content": text})
        if not text:
            # A silent turn with no tool call: nothing to say and nothing to do.
            self._done = True
            return Action(kind="finish")
        return Action(kind="say", text=text)

    # -- internals ---------------------------------------------------------

    def _absorb(self, ctx: RunContext) -> None:
        """Fold any steps the agent has not seen yet into its own transcript.

        Tool results are taken from ``ctx.last_result`` rather than from the
        recorded step, because the step keeps only a digest.
        """
        for step in ctx.steps[self._seen :]:
            self._append(step, ctx)
        self._seen = len(ctx.steps)

    def _append(self, step: Step, ctx: RunContext) -> None:
        if step.kind == "message" and step.role == "user":
            self._messages.append({"role": "user", "content": step.text})
        elif step.kind == "tool_call" and step.tool_call is not None:
            result = ctx.last_result
            payload = (
                result.to_json()
                if result is not None
                else {"ok": step.tool_call.ok, "message": step.tool_call.message}
            )
            self._messages.append(
                {
                    "role": "tool",
                    "tool_name": step.tool_call.name,
                    "content": json.dumps(payload, default=str),
                }
            )
        # Agent messages are appended when produced; thoughts and escalations
        # carry nothing the model needs to see again.

    def _chat(self, tools: list[dict[str, Any]]) -> dict[str, Any]:
        """Send one chat completion request and return the message object."""
        body = {
            "model": self.model,
            "messages": self._messages,
            "tools": tools,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "num_ctx": self.num_ctx,
                "seed": self._seed,
            },
        }
        request = urllib.request.Request(
            f"{self.host}/api/chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                data = json.load(response)
        except urllib.error.URLError as exc:  # pragma: no cover - network path
            raise RuntimeError(f"ollama request failed: {exc}") from exc
        self.last_tokens_in = int(data.get("prompt_eval_count") or 0)
        self.last_tokens_out = int(data.get("eval_count") or 0)
        self.last_cost_usd = 0.0
        message = data.get("message")
        return message if isinstance(message, dict) else {}


def build_ollama_agent(model: str, **kwargs: Any) -> OllamaAgent:
    """Return an :class:`OllamaAgent` for ``model``.

    Args:
        model: An Ollama model tag, for example ``qwen2.5:7b``.
        **kwargs: Passed through to :class:`OllamaAgent`.
    """
    return OllamaAgent(model, **kwargs)


def available_models(host: str = DEFAULT_HOST) -> list[str]:
    """Return the model tags the local Ollama daemon is serving.

    Returns an empty list if the daemon is not reachable, so a caller can tell
    "no daemon" from "no models" by its own means.
    """
    try:
        with urllib.request.urlopen(f"{host.rstrip('/')}/api/tags", timeout=5) as response:
            data = json.load(response)
    except (urllib.error.URLError, TimeoutError, OSError):
        return []
    return [m["name"] for m in data.get("models", []) if "name" in m]
