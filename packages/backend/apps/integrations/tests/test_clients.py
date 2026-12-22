import httpx
from openai import APIError, BadRequestError, OpenAI
import pytest
from unittest.mock import patch, Mock

from apps.integrations.openai.client import OpenAIClient, OPEN_AI_API_ERROR_MSG
from apps.integrations.openai.exceptions import OpenAIClientException

pytestmark = pytest.mark.django_db


class TestOpenAIClientGetSaasIdeas:
    @patch('apps.integrations.openai.client.settings')
    @patch.object(OpenAI, '__new__')
    def test_success(self, mock_openai_new, mock_settings, open_ai_completion_response_factory):
        OpenAIClient._client = None
        mock_settings.OPENAI_API_KEY = 'sk-test-key'
        mock_settings.OPENAI_MODEL = 'gpt-3.5-turbo'

        response_data = open_ai_completion_response_factory.create()
        mock_response = Mock()
        mock_response.choices = [
            Mock(
                message=Mock(content=choice["text"]),
                index=choice["index"],
                finish_reason=choice["finish_reason"],
            )
            for choice in response_data["choices"]
        ]

        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai_new.return_value = mock_client

        keywords = ['fitness', 'ai']
        result = OpenAIClient.get_saas_ideas(keywords)

        assert mock_client.chat.completions.create.called
        assert isinstance(result, str)
        assert len(result) > 0

    @patch('apps.integrations.openai.client.settings')
    @patch.object(OpenAI, '__new__')
    def test_api_exception(self, mock_openai_new, mock_settings):
        OpenAIClient._client = None
        mock_settings.OPENAI_API_KEY = 'sk-test-key'
        mock_settings.OPENAI_MODEL = 'gpt-3.5-turbo'

        api_error = APIError(message="The server had an error while processing your request.", request=None, body=None)

        mock_client = Mock()
        mock_client.chat.completions.create.side_effect = api_error
        mock_openai_new.return_value = mock_client

        with pytest.raises(OpenAIClientException) as error:
            OpenAIClient.get_saas_ideas(['idea'])

        assert str(error.value) == OPEN_AI_API_ERROR_MSG


def _bad_request(message, param):
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    response = httpx.Response(400, request=request)
    body = {"message": message, "type": "invalid_request_error", "param": param, "code": "unsupported_value"}
    return BadRequestError(message, response=response, body=body)


class TestOpenAIClientReasoningModels:
    @staticmethod
    def _completion(text):
        return Mock(choices=[Mock(message=Mock(content=text))])

    @patch('apps.integrations.openai.client.settings')
    @patch.object(OpenAI, '__new__')
    def test_retries_without_temperature_when_model_rejects_it(self, mock_openai_new, mock_settings):
        OpenAIClient._client = None
        mock_settings.OPENAI_API_KEY = 'sk-test-key'
        mock_settings.OPENAI_MODEL = 'gpt-5-mini'

        mock_client = Mock()
        mock_client.chat.completions.create.side_effect = [
            _bad_request("Unsupported value: 'temperature' does not support 0.8 with this model.", "temperature"),
            self._completion("Product Name: Idea"),
        ]
        mock_openai_new.return_value = mock_client

        result = OpenAIClient.get_saas_ideas(['fitness'])

        assert result == "Product Name: Idea"
        first_call, second_call = mock_client.chat.completions.create.call_args_list
        assert first_call.kwargs["temperature"] == 0.8
        assert "temperature" not in second_call.kwargs
        assert second_call.kwargs["model"] == 'gpt-5-mini'
        assert second_call.kwargs["max_completion_tokens"] == 2000

    @patch('apps.integrations.openai.client.settings')
    @patch.object(OpenAI, '__new__')
    def test_keeps_temperature_for_models_that_accept_it(self, mock_openai_new, mock_settings):
        OpenAIClient._client = None
        mock_settings.OPENAI_API_KEY = 'sk-test-key'
        mock_settings.OPENAI_MODEL = 'gpt-4o'

        mock_client = Mock()
        mock_client.chat.completions.create.return_value = self._completion("Product Name: Idea")
        mock_openai_new.return_value = mock_client

        OpenAIClient.get_saas_ideas(['fitness'])

        mock_client.chat.completions.create.assert_called_once()
        assert mock_client.chat.completions.create.call_args.kwargs["temperature"] == 0.8

    @patch('apps.integrations.openai.client.settings')
    @patch.object(OpenAI, '__new__')
    def test_falls_back_to_max_tokens_and_still_drops_temperature(self, mock_openai_new, mock_settings):
        OpenAIClient._client = None
        mock_settings.OPENAI_API_KEY = 'sk-test-key'
        mock_settings.OPENAI_MODEL = 'gpt-5-mini'

        mock_client = Mock()
        mock_client.chat.completions.create.side_effect = [
            _bad_request("Unsupported parameter: 'max_completion_tokens'", "max_completion_tokens"),
            _bad_request("Unsupported value: 'temperature' does not support 0.8", "temperature"),
            self._completion("Product Name: Idea"),
        ]
        mock_openai_new.return_value = mock_client

        result = OpenAIClient.get_saas_ideas(['fitness'])

        assert result == "Product Name: Idea"
        last_call = mock_client.chat.completions.create.call_args_list[-1]
        assert "temperature" not in last_call.kwargs
        assert last_call.kwargs["max_tokens"] == 2000
        assert "max_completion_tokens" not in last_call.kwargs

    @patch('apps.integrations.openai.client.settings')
    @patch.object(OpenAI, '__new__')
    def test_bad_request_on_other_param_still_fails(self, mock_openai_new, mock_settings):
        OpenAIClient._client = None
        mock_settings.OPENAI_API_KEY = 'sk-test-key'
        mock_settings.OPENAI_MODEL = 'gpt-5-mini'

        mock_client = Mock()
        mock_client.chat.completions.create.side_effect = _bad_request("Invalid value for 'messages'", "messages")
        mock_openai_new.return_value = mock_client

        with pytest.raises(OpenAIClientException):
            OpenAIClient.get_saas_ideas(['fitness'])

        for call in mock_client.chat.completions.create.call_args_list:
            assert call.kwargs["temperature"] == 0.8
