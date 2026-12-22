"""A scripted Anthropic client for the AC-17 test."""
import copy
from types import SimpleNamespace


def text(t):
    return SimpleNamespace(type="text", text=t)


def tool_use(id, name, input):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=input)


def resp(*blocks):
    return SimpleNamespace(content=list(blocks),
                           stop_reason="tool_use" if any(b.type == "tool_use" for b in blocks)
                           else "end_turn")


class ScriptedClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(copy.deepcopy(kw))
        return self.responses[len(self.calls) - 1]
