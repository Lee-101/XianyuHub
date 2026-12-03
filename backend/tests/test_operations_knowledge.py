import json

import httpx
import pytest

from app.domains.operations import knowledge
from app.intelligence.llm import ChatCompletionsProvider, LlmConfig, LLMGateway

URL = "/api/v1/operations/knowledge/ask"


@pytest.fixture
def bundled_materials(tmp_path, monkeypatch):
    monkeypatch.setattr(knowledge, "MATERIALS_DIR", tmp_path)
    (tmp_path / knowledge.MATERIAL_FILES["platform-rules"]).write_text(
        "# 平台规则示例\n\n## 第三方自动化\n\n实时搜索需要书面许可。\n\n## 退款\n\n退货运费遵循适用规则。",
        encoding="utf-8",
    )
    (tmp_path / knowledge.MATERIAL_FILES["methodology-current"]).write_text(
        "# 运营方法示例\n\n## 五维验货源\n\n通过标准包括核对评价、运费、售后和响应。",
        encoding="utf-8",
    )
    (tmp_path / knowledge.MATERIAL_FILES["methodology"]).write_text(
        "# 历史资料\n\n## 不应检索的归档\n\n第三方自动化实时搜索书面许可。", encoding="utf-8",
    )
    knowledge._bundled_passages.cache_clear()
    yield
    knowledge._bundled_passages.cache_clear()


async def test_knowledge_quotes_current_rules_and_excludes_archives(admin_client, monkeypatch, bundled_materials):
    class NoModel:
        available = False

    monkeypatch.setattr(knowledge, "get_llm", NoModel)
    response = await admin_client.post(URL, json={"question": "第三方自动化实时搜索是否需要书面许可？"})
    assert response.status_code == 200, response.text
    citations = response.json()["citations"]
    assert any(c["material_id"] == "platform-rules" and "书面许可" in c["excerpt"] for c in citations)
    assert {c["material_id"] for c in citations} <= {"platform-rules", "methodology-current"}
    assert {p.material_id for p in knowledge._bundled_passages()} == {"platform-rules", "methodology-current"}

    practice = await admin_client.post(URL, json={"question": "五维验货源怎么核对评价、运费、售后和响应？"})
    assert practice.status_code == 200, practice.text
    assert any(
        c["material_id"] == "methodology-current" and c["anchor"] == "section-1" and "通过标准" in c["excerpt"]
        for c in practice.json()["citations"]
    )


async def test_knowledge_finds_uploaded_passage_and_labels_retrieval_without_model(admin_client, monkeypatch):
    class NoModel:
        available = False

    monkeypatch.setattr(knowledge, "get_llm", NoModel)
    uploaded = await admin_client.post(
        "/api/v1/operations/documents",
        files={"file": ("温控箱核验.md", "# 样品流程\n\n## 温控箱核验\n\n温控箱的探头需先和基准温度计比对。".encode())},
    )
    assert uploaded.status_code == 201, uploaded.text
    response = await admin_client.post(URL, json={"question": "温控箱探头怎么核验？"})
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer["mode"] == "retrieval"
    assert "模型当前不可用" in answer["answer"]
    best = answer["citations"][0]
    assert best["material_id"] == uploaded.json()["id"]
    assert best["anchor"] == "section-1"
    assert "基准温度计" in best["excerpt"]

    unrelated = await admin_client.post(URL, json={"question": "quasarvortexqwert"})
    assert unrelated.json()["mode"] == "not_found"
    assert unrelated.json()["citations"] == []


async def test_knowledge_keeps_only_valid_model_citations(admin_client, monkeypatch, bundled_materials):
    class FakeModel:
        available = True
        citations = "1, 42"

        async def complete_text(self, tier, system, messages, **kwargs):
            assert "严禁编造出处" in system
            assert "用自己的话给结论" in system
            assert "退货" in messages[0].content
            return f"<think>不向用户展示的内容</think>\n先核对退货条件。\n\n依据编号：{self.citations}"

    model = FakeModel()
    monkeypatch.setattr(knowledge, "get_llm", lambda: model)
    response = await admin_client.post(URL, json={"question": "退货运费由谁承担？"})
    assert response.status_code == 200, response.text
    assert response.json()["mode"] == "answer"
    assert response.json()["answer"] == "先核对退货条件。"
    assert len(response.json()["citations"]) == 1
    model.citations = "1001"
    response = await admin_client.post(URL, json={"question": "退货运费由谁承担？"})
    assert response.json()["mode"] == "retrieval"


async def test_knowledge_clarifies_and_searches_again_using_the_conversation(admin_client, monkeypatch):
    original = "记录防震柜螺栓扭矩，再检查柜体水平。"
    uploaded = await admin_client.post(
        "/api/v1/operations/documents",
        files={"file": ("防震柜.md", f"## 到货测试\n\n{original}".encode())},
    )
    assert uploaded.status_code == 201, uploaded.text
    initial_question = "样品开箱要检查什么？"
    clarification = "样品的类型或型号是什么？"
    summary = "**先检查紧固件和柜体。**\n\n1. 记下螺栓的扭矩。\n2. 确认柜体摆放平整。"
    calls = []

    def model_response(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/v1/chat/completions"
        assert "response_format" not in body
        assert "严禁编造出处" in body["messages"][0]["content"]
        payload = json.loads(body["messages"][1]["content"])
        calls.append(payload)
        if len(calls) == 1:
            text = f"追问：{clarification}"
        elif len(calls) == 2:
            assert payload["对话"] == [{"question": initial_question, "answer": clarification}]
            assert payload["资料"] == []
            text = "补查：qz71-vibration-enclosure"
        elif len(calls) == 3:
            assert payload["已尝试检索"] == ["qz71", "qz71-vibration-enclosure"]
            text = "补查：防震柜 到货测试"
        else:
            assert payload["可继续检索"] is False
            reference = next(item for item in payload["资料"] if original in item["原文"])
            text = f"{summary}\n\n依据编号：{reference['编号']}"
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    provider = ChatCompletionsProvider("", "https://demo.invalid/v1", 5, httpx.MockTransport(model_response))
    gateway = LLMGateway(provider=provider, config=LlmConfig(model_chat="demo"))
    monkeypatch.setattr(knowledge, "get_llm", lambda: gateway)
    try:
        first = await admin_client.post(URL, json={"question": initial_question})
        assert first.status_code == 200, first.text
        assert first.json() == {"mode": "clarify", "answer": clarification, "citations": []}
        second = await admin_client.post(
            URL,
            json={"question": "qz71", "history": [{"question": initial_question, "answer": clarification}]},
            headers={"Accept": "text/event-stream"},
        )
        assert second.status_code == 200, second.text
        assert second.headers["content-type"].startswith("text/event-stream")
        events = [json.loads(frame[6:]) for frame in second.text.split("\n\n") if frame.startswith("data: ")]
        assert [event["stage"] for event in events[:-1]] == [
            "retrieving", "generating", "refining", "generating", "refining", "generating",
        ]
        assert [event["matches"] for event in events[:-1] if event["stage"] == "generating"] == [
            0, 0, len(calls[-1]["资料"]),
        ]
        answer = events[-1]
        assert answer["mode"] == "answer"
        assert answer["answer"] == summary
        assert answer["citations"][0]["material_id"] == uploaded.json()["id"]
        assert answer["citations"][0]["anchor"] == "section-1"
        assert len(calls) == gateway.usage.calls == 4
    finally:
        await gateway.aclose()
