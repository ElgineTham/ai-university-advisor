"""Every kwarg sent to messages.create binds to the installed SDK's real signature
(spec: rag-backend AC-9; applies to AnthropicLLM and advisor.agent.Agent). Signature only,
no client and no network."""
import inspect

import pytest
from anthropic.resources.messages import Messages

from advisor.agent import Agent
from advisor.knowledge.llm import AnthropicLLM

from agent_helpers import ScriptedClient, real_toolbox, resp, text, tool_use

SIGNATURE = inspect.signature(Messages.create)


def assert_binds(kwargs):
    SIGNATURE.bind(None, **kwargs)  # None stands for self; raises TypeError on a bad kwarg


@pytest.mark.parametrize("unknown", ["definitely_not_a_kwarg", "temperature"])
def test_ac9_control_signature_check_rejects_unknown_kwarg(unknown):
    good = dict(model="m", max_tokens=1, messages=[])
    assert_binds(good)
    with pytest.raises(TypeError, match=unknown):
        assert_binds({**good, unknown: 0})


def test_ac9_anthropic_llm_kwargs_bind_to_installed_sdk():
    client = ScriptedClient([resp(text("hi"))])
    AnthropicLLM(model="m", client=client)("SYS", "USER")
    assert len(client.calls) == 1
    assert_binds(client.calls[0])


def test_ac9_agent_kwargs_bind_on_first_call_and_after_tool_round():
    client = ScriptedClient([
        resp(tool_use("t1", "get_course", {"course_id": "cse332"})),
        resp(text("CSE 332 requires CSE 311 [1].")),
    ])
    Agent(real_toolbox(), client=client).ask("What is CSE 332?")
    assert len(client.calls) == 2
    assert client.calls[1]["messages"][-1]["content"][0]["type"] == "tool_result"
    for kwargs in client.calls:
        assert_binds(kwargs)
