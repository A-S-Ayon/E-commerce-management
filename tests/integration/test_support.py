from types import SimpleNamespace

import pytest
from pydantic import SecretStr


def test_commerce_starts_with_support_disabled(client, shop):
    assert client.get("/support/status").json() == {"status": "disabled"}
    assert client.get("/products").status_code == 200
    assert client.post("/support/chat", headers=shop["buyer"]["headers"], json={
        "message": "Hello",
    }).status_code == 503


@pytest.mark.parametrize("fails", [False, True])
def test_support_provider_lifecycle(client, shop, monkeypatch, fails):
    from fastapi.testclient import TestClient

    from app.config import settings
    from app.main import app

    class Graph:
        async def ainvoke(self, state, config):
            assert state == {"messages": [("user", "Hello")]}
            assert config == {"recursion_limit": 8}
            if fails:
                raise TimeoutError("synthetic private provider error")
            return {"messages": [SimpleNamespace(text="Hello shopper")]}

    monkeypatch.setattr(settings, "SUPPORT_MODE", "stateless")
    monkeypatch.setattr("app.support.graph.build_graph", lambda _: Graph())
    # Reuse the existing lifespan and database. Reconfigure support as startup does.
    from app.support.routes import configure_support

    configure_support(app)
    headers = shop["buyer"]["headers"]
    http: TestClient = client
    assert http.get("/support/status").json() == {"status": "ready"}
    assert http.post("/support/chat", headers=headers, json={"message": "x" * 2001}).status_code == 422
    response = http.post("/support/chat", headers=headers, json={"message": "Hello"})
    if fails:
        assert response.status_code == 503 and "private" not in response.text
        assert http.get("/support/status").json() == {"status": "degraded"}
    else:
        assert response.status_code == 200 and response.json() == {"reply": "Hello shopper"}


def test_read_only_tools_and_metadata_contract(client, monkeypatch):
    from app.config import settings
    from app.support.retrival import render_hits
    from app.support.tools import make_tools

    monkeypatch.setattr(settings, "SUPPORT_RETRIEVAL_URL", None)
    monkeypatch.setattr(settings, "SUPPORT_RETRIEVAL_KEY", None)
    assert [tool.name for tool in make_tools(settings)] == ["check_product_availability"]
    monkeypatch.setattr(settings, "SUPPORT_RETRIEVAL_URL", "https://local-test.supabase.co")
    monkeypatch.setattr(settings, "SUPPORT_RETRIEVAL_KEY", SecretStr("fixture"))
    assert {tool.name for tool in make_tools(settings)} == {
        "check_product_availability", "search_documents",
    }
    assert render_hits([
        {"content": "Refunds are allowed.", "metadata": {"filename": "Store policy"}},
        {"content": "Refunds are allowed."},
        {"content": 4},
    ]) == "Source: Store policy\nRefunds are allowed."
    assert render_hits([]) == "No matching store policy was found."
    with pytest.raises(ValueError):
        render_hits([{"content": None}])


def test_missing_support_key_leaves_commerce_available(client, shop, monkeypatch):
    from app.config import settings
    from app.main import app
    from app.support.routes import configure_support

    monkeypatch.setattr(settings, "SUPPORT_MODE", "stateless")
    monkeypatch.setattr(settings, "COHERE_API_KEY", None)
    configure_support(app)
    assert client.get("/support/status").json() == {"status": "degraded"}
    assert client.get("/products").status_code == 200
    assert client.post(
        "/support/chat", headers=shop["buyer"]["headers"], json={"message": "Hello"},
    ).status_code == 503


def test_stateless_graph_with_mocked_model(client, shop, monkeypatch):
    from langchain_core.messages import AIMessage

    from app.config import settings
    from app.main import app
    from app.support.routes import configure_support

    class MockModel:
        def __init__(self, **_):
            pass

        def bind_tools(self, tools):
            assert [tool.name for tool in tools] == ["check_product_availability"]
            return self

        async def ainvoke(self, messages):
            assert len(messages) == 2
            assert messages[-1].content == "Hello"
            return AIMessage(content="Hello shopper")

    monkeypatch.setattr(settings, "SUPPORT_MODE", "stateless")
    monkeypatch.setattr("app.support.graph.ChatCohere", MockModel)
    configure_support(app)
    response = client.post(
        "/support/chat", headers=shop["buyer"]["headers"], json={"message": "Hello"},
    )
    assert response.status_code == 200 and response.json() == {"reply": "Hello shopper"}
