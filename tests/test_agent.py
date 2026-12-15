from types import SimpleNamespace
from unittest.mock import Mock

import src.agent as agent


FALLBACK_MESSAGE = "Gateway connection failed. Rerouting to human agent."
EMPTY_RESPONSE_MESSAGE = "(The gateway returned an empty response.)"


def _configured_gateway(monkeypatch) -> None:
    monkeypatch.setenv("TRUEFOUNDRY_GATEWAY_URL", "https://gateway.example.test/v1")
    monkeypatch.setenv("TRUEFOUNDRY_API_KEY", "test-api-key")


def _completion(content):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def test_missing_config_skips_client_call(monkeypatch):
    monkeypatch.delenv("TRUEFOUNDRY_GATEWAY_URL", raising=False)
    monkeypatch.delenv("TRUEFOUNDRY_API_KEY", raising=False)
    mock_client = Mock()
    monkeypatch.setattr(agent, "client", mock_client)

    reply = agent.chat_with_agent([{"role": "user", "content": "Hello"}])

    assert reply == FALLBACK_MESSAGE
    mock_client.chat.completions.create.assert_not_called()


def test_client_exception_returns_graceful_fallback(monkeypatch):
    _configured_gateway(monkeypatch)
    mock_client = Mock()
    mock_client.chat.completions.create.side_effect = RuntimeError("gateway down")
    monkeypatch.setattr(agent, "client", mock_client)

    reply = agent.chat_with_agent([{"role": "user", "content": "Hello"}])

    assert reply == FALLBACK_MESSAGE


def test_successful_completion_returns_stripped_content(monkeypatch):
    _configured_gateway(monkeypatch)
    mock_client = Mock()
    mock_client.chat.completions.create.return_value = _completion("  Welcome!  \n")
    monkeypatch.setattr(agent, "client", mock_client)

    reply = agent.chat_with_agent([{"role": "user", "content": "Hello"}])

    assert reply == "Welcome!"


def test_empty_completion_returns_empty_response_message(monkeypatch):
    _configured_gateway(monkeypatch)
    mock_client = Mock()
    mock_client.chat.completions.create.return_value = _completion(None)
    monkeypatch.setattr(agent, "client", mock_client)

    reply = agent.chat_with_agent([{"role": "user", "content": "Hello"}])

    assert reply == EMPTY_RESPONSE_MESSAGE


def test_mcp_integration_fqn_adds_mcp_servers(monkeypatch):
    _configured_gateway(monkeypatch)
    monkeypatch.setattr(agent, "MCP_INTEGRATION_FQN", "acme/hospitality-pms")
    mock_client = Mock()
    mock_client.chat.completions.create.return_value = _completion("Done")
    monkeypatch.setattr(agent, "client", mock_client)

    agent.chat_with_agent([{"role": "user", "content": "Find room 101"}])

    mock_client.chat.completions.create.assert_called_once_with(
        model=agent.TRIAGE_MODEL,
        messages=[{"role": "user", "content": "Find room 101"}],
        extra_body={
            "mcp_servers": [
                {
                    "integration_fqn": "acme/hospitality-pms",
                    "enable_all_tools": True,
                }
            ]
        },
    )
