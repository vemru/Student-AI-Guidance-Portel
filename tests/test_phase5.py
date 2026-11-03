import os
import sys
import tempfile
import pytest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.abspath("."), "eval"))
import run_eval  # noqa: E402


def test_pick_split_dev_and_unknown_questions():
    questions = [
        {"id": "q1", "question": "a", "split": "dev"},
        {"id": "q2", "question": "b", "split": "held_out"},
        {"id": "q3", "question": "c"},
    ]
    dev = run_eval.pick_split(questions, "dev")
    held = run_eval.pick_split(questions, "held_out")
    assert [q["id"] for q in dev] == ["q1", "q3"]
    assert [q["id"] for q in held] == ["q2"]


def test_retrieval_eval_full_ablation_cells():
    # Expected chunk is ranked 7th by similarity but 1st after re-rank
    now = 1800000000
    fresh_old = now - 400 * 86400
    expected = {
        "text": "official outlook text",
        "similarity": 0.25,
        "metadata": {"source_type": "official", "fetched_at": now,
                     "source_url": "https://gov.example/outlook", "title": "Outlook"},
    }
    distractors = [{
        "text": f"distractor {i}",
        "similarity": 0.30,
        "metadata": {"source_type": "official", "fetched_at": fresh_old,
                     "source_url": f"https://example{i}.gov/page", "title": f"D{i}"},
    } for i in range(6)]

    questions = [{
        "id": "q1",
        "question": "job outlook check",
        "country": "US",
        "expected_urls": ["https://gov.example/outlook"],
    }]
    web_hit = {"title": "Web page", "url": "https://web.example/1", "snippet": "s",
               "date": "2026-10-01", "label": "OTHER", "position": 1}

    with patch("app.llm.embed", return_value=[[0.1] * 8]), \
         patch("app.store.query_chunks", return_value=[expected] + distractors), \
         patch("app.search.web_search", return_value=[web_hit]) as ws:
        result = run_eval.run_retrieval(questions)

    cells = result["cells"]
    assert result["total"] == 1
    assert cells["rerank_on_no_live"] == (1, 1)
    assert cells["rerank_off_no_live"] == (0, 1)
    assert cells["rerank_on_with_live"] == (1, 1)
    assert cells["rerank_off_with_live"] == (0, 1)
    assert ws.call_count == 2  # one live attempt per rerank variant


def test_retrieval_no_live_skips_search_entirely():
    now = 1800000000
    chunks = [{
        "text": "official outlook text",
        "similarity": 0.9,
        "metadata": {"source_type": "official", "fetched_at": now,
                     "source_url": "https://gov.example/outlook", "title": "Outlook"},
    }]
    questions = [{"id": "q1", "question": "job outlook check", "country": "US",
                  "expected_urls": ["https://gov.example/outlook"]}]

    with patch("app.llm.embed", return_value=[[0.1] * 8]), \
         patch("app.store.query_chunks", return_value=chunks), \
         patch("app.search.web_search") as ws:
        result = run_eval.run_retrieval(questions, with_live=False)

    ws.assert_not_called()
    assert result["cells"]["rerank_on_no_live"] == (1, 1)
    assert result["cells"]["rerank_off_no_live"] == (1, 1)
    assert result["cells"]["rerank_on_with_live"] is None
    assert result["cells"]["rerank_off_with_live"] is None


def test_answer_report_contains_answer_sources_and_latency():
    questions = [
        {"id": "q1", "question": "How do I plan my study path?", "profile": {"country": "US"}},
        {"id": "q2", "question": "held out question", "split": "held_out"},
    ]
    chunks = [
        {"text": "Chunk one about study paths.", "similarity": 0.9,
         "metadata": {"source_type": "official", "fetched_at": 1700000000,
                      "source_url": "https://gov.example/one", "title": "Page One"}},
        {"text": "Chunk two about study paths.", "similarity": 0.85,
         "metadata": {"source_type": "api", "fetched_at": 1700000000,
                      "source_url": "https://api.example/two", "title": "Page Two"}},
    ]

    with patch("app.llm.plan", return_value={
        "profile_update": {}, "topic": "general", "needs_fresh": False,
        "queries": ["study path"]}), \
         patch("app.llm.ask", return_value="Guidance with a cited fact [1]."), \
         patch("app.llm.embed", return_value=[[0.1] * 8]), \
         patch("app.store.query_chunks", return_value=chunks), \
         patch("app.search.web_search", side_effect=Exception("no network")), \
         tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "report.md")
        run_eval.run_answers(run_eval.pick_split(questions, "dev"), "dev", out)
        report = open(out, encoding="utf-8").read()

    assert "Split: dev" in report
    assert "q1" in report
    assert "How do I plan my study path?" in report
    assert "Guidance with a cited fact [1]." in report
    assert "https://gov.example/one" in report
    assert "OFFICIAL" in report
    assert "Latency" in report
    assert "held out question" not in report  # held_out excluded from dev run


def test_answer_report_records_llm_errors_and_continues():
    questions = [
        {"id": "q1", "question": "How do I plan my study path?"},
        {"id": "q2", "question": "Second question"},
    ]
    chunks = [{
        "text": "chunk", "similarity": 0.9,
        "metadata": {"source_type": "official", "fetched_at": 1700000000,
                     "source_url": "https://gov.example/one", "title": "Page One"},
    }]

    with patch("app.llm.plan", return_value={
        "profile_update": {}, "topic": "general", "needs_fresh": False,
        "queries": ["plan"]}), \
         patch("app.llm.ask", side_effect=Exception("key rejects connection")), \
         patch("app.llm.embed", return_value=[[0.1] * 8]), \
         patch("app.store.query_chunks", return_value=chunks), \
         patch("app.search.web_search", return_value=[]), \
         tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "report.md")
        run_eval.run_answers(run_eval.pick_split(questions, "dev"), "dev", out)
        report = open(out, encoding="utf-8").read()

    assert report.count("ERROR") == 2
    assert "q1" in report and "q2" in report


def test_answer_no_live_uses_index_only():
    questions = [{"id": "q1", "question": "What are the fees for this course?"}]
    chunks = [
        {"text": "Chunk one about fees.", "similarity": 0.9,
         "metadata": {"source_type": "official", "fetched_at": 1700000000,
                      "source_url": "https://gov.example/fees", "title": "Fees Page"}},
        {"text": "Chunk two about fees.", "similarity": 0.85,
         "metadata": {"source_type": "official", "fetched_at": 1700000000,
                      "source_url": "https://gov.example/fess2", "title": "Fees Two"}},
    ]
    live_item = {"title": "Latest Fee Update", "url": "https://news.example/fees",
                 "snippet": "Fees revised.", "date": "2026-10-01", "label": "OFFICIAL"}

    with patch("app.llm.plan", return_value={
        "profile_update": {}, "topic": "general", "needs_fresh": True,
        "queries": ["course fees"]}), \
         patch("app.llm.ask", return_value="Facts with a citation [1]."), \
         patch("app.llm.embed", return_value=[[0.1] * 8]), \
         patch("app.store.query_chunks", return_value=chunks), \
         patch("app.search.web_search", return_value=[live_item]), \
         tempfile.TemporaryDirectory() as tmp:
        out_live = os.path.join(tmp, "live.md")
        run_eval.run_answers(questions, "dev", out_live)
        live_report = open(out_live, encoding="utf-8").read()

        out_nolive = os.path.join(tmp, "nolive.md")
        run_eval.run_answers(questions, "dev", out_nolive, with_live=False)
        nolive_report = open(out_nolive, encoding="utf-8").read()

    assert "Live search: enabled" in live_report
    assert "https://news.example/fees" in live_report
    assert "Live search: disabled" in nolive_report
    assert "https://news.example/fees" not in nolive_report
    assert "https://gov.example/fees" in nolive_report  # answered from the index


def test_only_filter_selects_ids_and_main_rejects_unknown(capsys):
    questions = [{"id": "q1"}, {"id": "q2"}, {"id": "q3"}]

    picked, unknown = run_eval.select_only(questions, "q3, q1")
    assert [q["id"] for q in picked] == ["q1", "q3"]
    assert unknown == []
    picked, unknown = run_eval.select_only(questions, "q1,q9")
    assert [q["id"] for q in picked] == ["q1"]
    assert unknown == ["q9"]

    with patch.object(run_eval, "load_questions", return_value=questions), \
         patch.object(sys, "argv", ["run_eval.py", "answers", "--split", "dev",
                                    "--only", "q9"]), \
         pytest.raises(SystemExit) as exc:
        run_eval.main()
    assert exc.value.code == 2
    assert "unknown question id" in capsys.readouterr().err


def test_stop_on_error_halts_run_and_counts_llm_calls(capsys):
    questions = [
        {"id": "q1", "question": "How do I plan my study path?"},
        {"id": "q2", "question": "Second question"},
        {"id": "q3", "question": "Third question"},
    ]
    chunks = [{
        "text": "chunk", "similarity": 0.9,
        "metadata": {"source_type": "official", "fetched_at": 1700000000,
                     "source_url": "https://gov.example/one", "title": "Page One"},
    }]

    with patch("app.llm.plan", return_value={
        "profile_update": {}, "topic": "general", "needs_fresh": False,
        "queries": ["plan"]}), \
         patch("app.llm.ask", side_effect=["Fine [1].", Exception("provider 503")]), \
         patch("app.llm.embed", return_value=[[0.1] * 8]), \
         patch("app.store.query_chunks", return_value=chunks), \
         patch("app.search.web_search", return_value=[]), \
         tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "report.md")
        run_eval.run_answers(questions, "dev", out, stop_on_error=True)
        report = open(out, encoding="utf-8").read()
        captured = capsys.readouterr().out

    assert "q1" in report and "q2" in report
    assert "q3" not in report  # never attempted once the run stopped
    assert "Not run: q3" in captured
    assert "LLM calls: planner=2 answer=2" in captured  # q2's failed ask attempt counts too
