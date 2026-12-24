"""
Tests for the OpenAI chat completion requests sent by the three AI Assistant paths.
"""

import asyncio
import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from django.urls import reverse
from openai import BadRequestError
from rest_framework.test import APIClient

from apps.integrations.ai_assistant.consumer import AiAssistantConsumer
from apps.integrations.ai_assistant.subscription import AiChatSubscription, SendAiMessageMutation

ANSWER = "You have 5 active projects."
MCP_TOOLS = [{"name": "get_crud_demo_items"}]
OPENAI_TOOLS = [{"type": "function", "function": {"name": "get_crud_demo_items", "parameters": {"type": "object"}}}]


class FakeOpenAI:
    """Asks for one tool call, then answers. Responds 400 to any parameter listed in `rejected_params`."""

    def __init__(self, rejected_params=()):
        self.rejected_params = rejected_params
        self.accepted_requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **params):
        for param in self.rejected_params:
            if param in params:
                raise self._unsupported_parameter(param)

        # The caller keeps appending to the same messages list
        self.accepted_requests.append(copy.deepcopy(params))
        tool_answered = any(message["role"] == "tool" for message in params["messages"])
        if params.get("tools") and not tool_answered:
            function = SimpleNamespace(name="get_crud_demo_items", arguments="{}")
            tool_call = SimpleNamespace(id="call_1", type="function", function=function)
            return self._completion(content=None, tool_calls=[tool_call])
        return self._completion(content=ANSWER, tool_calls=None)

    @staticmethod
    def _completion(**message):
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(**message))])

    @staticmethod
    def _unsupported_parameter(param):
        message = f"Unsupported parameter: '{param}' is not supported with this model."
        response = httpx.Response(400, request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"))
        body = {"message": message, "type": "invalid_request_error", "param": param, "code": "unsupported_parameter"}
        return BadRequestError(message, response=response, body=body)


def _mcp_client(with_tools):
    mcp_client = MagicMock()
    mcp_client.list_tools.return_value = MCP_TOOLS if with_tools else []
    mcp_client.filter_tools_by_permission.side_effect = lambda tools: tools
    mcp_client.convert_to_openai_tools.return_value = OPENAI_TOOLS
    mcp_client.call_tool.return_value = {"result": '{"count": 5}'}
    mcp_client.get_user_permissions.return_value = set()
    return mcp_client


@pytest.fixture
def ask_over_http(user, tenant_factory, tenant_membership_factory):
    def ask(openai_client, with_tools=True):
        tenant = tenant_factory()
        tenant_membership_factory(user=user, tenant=tenant, is_accepted=True)
        client = APIClient()
        client.force_authenticate(user=user)
        with (
            patch("apps.integrations.ai_assistant.views.OpenAI", return_value=openai_client),
            patch("apps.integrations.ai_assistant.views.MCPClient", return_value=_mcp_client(with_tools)),
            patch("apps.integrations.ai_assistant.views.time.sleep"),
        ):
            response = client.post(
                reverse("ai_assistant_chat", kwargs={"tenant_id": str(tenant.id)}),
                {"message": "How many active projects?"},
                format="json",
            )
            stream = b"".join(response.streaming_content).decode()
        assert "event: error" not in stream
        assert "event: done" in stream

    return ask


@pytest.fixture
def ask_over_graphql():
    def ask(openai_client, with_tools=True):
        with (
            patch("openai.OpenAI", return_value=openai_client),
            patch("apps.integrations.ai_assistant.views.MCPClient", return_value=_mcp_client(with_tools)),
            patch.object(AiChatSubscription, "broadcast", new_callable=AsyncMock) as broadcast,
        ):
            asyncio.run(
                SendAiMessageMutation._process_message(1, "How many active projects?", "tenant-1", "conv-1", [], "jwt")
            )
        events = [call.kwargs["payload"] for call in broadcast.call_args_list]
        assert events[-1]["event_type"] == "done", events[-1]
        assert "".join(event["text"] for event in events if event["event_type"] == "content") == ANSWER

    return ask


@pytest.fixture
def ask_over_websocket():
    def ask(openai_client, with_tools=True):
        consumer = AiAssistantConsumer()
        consumer.rate_limiter = None
        consumer.tenant_id = "tenant-1"
        consumer.openai_client = openai_client
        consumer.mcp_client = _mcp_client(with_tools)
        consumer.send_json = AsyncMock()
        asyncio.run(consumer.handle_chat_message("How many active projects?"))
        events = [call.args[0] for call in consumer.send_json.call_args_list]
        assert events[-1]["type"] == "done", events[-1]
        assert "".join(event["text"] for event in events if event["type"] == "content") == ANSWER

    return ask


@pytest.fixture(params=["ask_over_http", "ask_over_graphql", "ask_over_websocket"])
def ask(request):
    return request.getfixturevalue(request.param)


@pytest.mark.django_db
class TestAssistantCompletions:
    def test_sends_configured_model_before_and_after_a_tool_call(self, ask, settings):
        settings.OPENAI_MODEL = "gpt-5.4"
        openai_client = FakeOpenAI()

        ask(openai_client)

        assert [request["model"] for request in openai_client.accepted_requests] == ["gpt-5.4", "gpt-5.4"]
        assert openai_client.accepted_requests[-1]["messages"][-1]["role"] == "tool"

    @pytest.mark.parametrize("rejected_params", [("temperature",), ("max_tokens",), ("temperature", "max_tokens")])
    def test_answers_when_the_model_rejects_a_parameter(self, ask, settings, rejected_params):
        settings.OPENAI_MODEL = "gpt-5.4"
        openai_client = FakeOpenAI(rejected_params=rejected_params)

        ask(openai_client)

        assert len(openai_client.accepted_requests) == 2
        for request in openai_client.accepted_requests:
            assert request["max_completion_tokens"] == 2000

    @pytest.mark.parametrize("model", ["gpt-6-luna", "gpt-6-luna-2026-10-01"])
    def test_gpt_6_luna_sends_tools_without_reasoning(self, ask, settings, model):
        settings.OPENAI_MODEL = model
        openai_client = FakeOpenAI()

        ask(openai_client)

        assert len(openai_client.accepted_requests) == 2
        for request in openai_client.accepted_requests:
            assert request["tools"] == OPENAI_TOOLS
            assert request["reasoning_effort"] == "none"

    @pytest.mark.parametrize(("model", "with_tools"), [("gpt-6-luna", False), ("gpt-5.1", True), ("gpt-5.4", True)])
    def test_leaves_reasoning_effort_unset_otherwise(self, ask, settings, model, with_tools):
        settings.OPENAI_MODEL = model
        openai_client = FakeOpenAI()

        ask(openai_client, with_tools=with_tools)

        for request in openai_client.accepted_requests:
            assert "reasoning_effort" not in request
