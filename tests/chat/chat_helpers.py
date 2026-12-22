"""Fakes for tests/chat (spec: specs/chat-page.md). No network, key or embedding model."""
import copy
from types import SimpleNamespace

from advisor.agent import Agent
from advisor.tools import Toolbox


def text(t):
    return SimpleNamespace(type="text", text=t)


def tool_use(id, name, input):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=input)


def resp(*blocks):
    return SimpleNamespace(content=list(blocks),
                           stop_reason="tool_use" if any(b.type == "tool_use" for b in blocks)
                           else "end_turn")


class ScriptedClient:
    """Records a deep copy of each messages.create call. The last response repeats."""

    def __init__(self, *responses):
        self.responses = list(responses) or [resp(text("CHAT: Hello."))]
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(copy.deepcopy(kw))
        return self.responses[min(len(self.calls), len(self.responses)) - 1]


def make_agent(*responses, **kw):
    client = ScriptedClient(*responses)
    return Agent(Toolbox(), client=client, **kw), client


def user(content):
    return {"role": "user", "content": content}


def bot(content):
    return {"role": "assistant", "content": content}


def exchanges(n):
    """A valid history of n exchanges (2n messages)."""
    out = []
    for i in range(n):
        out += [user(f"question {i}"), bot(f"answer {i}")]
    return out


GOOD = [user("earlier question"), bot("earlier answer")]

# (id, history) pairs that each break exactly one history rule.
BROKEN = [
    ("empty_str", ""),
    ("str", "hello"),
    ("zero", 0),
    ("false", False),
    ("empty_dict", {}),
    ("one_dict", user("a")),
    ("item_str", ["a", "b"]),
    ("item_none", [None, None]),
    ("item_list", [["user", "a"], ["assistant", "b"]]),
    ("extra_key", [dict(user("a"), name="x"), bot("b")]),
    ("extra_key_assistant", [user("a"), dict(bot("b"), citations=[])]),
    ("no_content", [{"role": "user"}, bot("b")]),
    ("no_role", [{"content": "a"}, bot("b")]),
    ("renamed_key", [{"role": "user", "text": "a"}, bot("b")]),
    ("system_role", [{"role": "system", "content": "a"}, bot("b")]),
    ("capital_role", [{"role": "User", "content": "a"}, bot("b")]),
    ("null_role", [{"role": None, "content": "a"}, bot("b")]),
    ("starts_with_assistant", [bot("a"), user("b")]),
    ("assistant_pair_only_second_half", [bot("a"), bot("b")]),
    ("ends_with_user", [user("a")]),
    ("odd_length", [user("a"), bot("b"), user("c")]),
    ("two_users", [user("a"), user("b"), user("c"), bot("d")]),
    ("two_assistants", [user("a"), bot("b"), bot("c"), bot("d")]),
    ("content_none", [user(None), bot("b")]),
    ("content_int", [user("a"), bot(5)]),
    ("content_blocks", [user("a"), bot([{"type": "text", "text": "b"}])]),
    ("user_empty", [user(""), bot("b")]),
    ("user_blank", [user("  \n\t "), bot("b")]),
    ("assistant_empty", [user("a"), bot("")]),
    ("assistant_blank", [user("a"), bot("   ")]),
    ("user_1001", [user("u" * 1001), bot("b")]),
    ("assistant_12001", [user("a"), bot("a" * 12001)]),
    ("22_messages", exchanges(11)),
]
