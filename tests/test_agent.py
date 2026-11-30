"""Unit tests for organizer.agent."""

from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

import organizer.agent as agent_mod
from organizer.agent import PlanItem, ensure_model_available, run_agent


class _AttrDict(dict):
    """Dict that also supports attribute access, matching Ollama SDK responses."""

    def __getattr__(self, name: str):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


def _make_chat_response(
    content: str = "",
    tool_calls: list[tuple[str, dict]] | None = None,
) -> _AttrDict:
    calls = [
        _AttrDict(
            function=_AttrDict(name=fn_name, arguments=fn_args),
        )
        for fn_name, fn_args in (tool_calls or [])
    ]
    return _AttrDict(
        message=_AttrDict(
            role="assistant",
            content=content,
            tool_calls=calls or None,
        )
    )


def _make_list_response(model_names: list[str]) -> _AttrDict:
    return _AttrDict(
        models=[_AttrDict(model=name, name=name) for name in model_names]
    )


@contextmanager
def _patch_ollama(
    *,
    list_fn=None,
    chat_fn=None,
    pull_fn=None,
    create_fn=None,
):
    """Patch `ollama` whether imported lazily inside functions or at module top."""
    fake_ollama = types.ModuleType("ollama")
    fake_ollama.list = list_fn or MagicMock(return_value=_make_list_response([]))
    fake_ollama.chat = chat_fn or MagicMock()
    fake_ollama.pull = pull_fn or MagicMock()
    fake_ollama.create = create_fn or MagicMock()

    with patch.dict(sys.modules, {"ollama": fake_ollama}):
        if hasattr(agent_mod, "ollama"):
            with patch.object(agent_mod, "ollama", fake_ollama):
                yield fake_ollama
        else:
            yield fake_ollama


class TestPlanItem(unittest.TestCase):
    def test_plan_item_fields(self) -> None:
        item = PlanItem(
            source="inv.pdf",
            destination="Finance/inv.pdf",
            reason="Invoice document",
        )
        self.assertEqual(item.source, "inv.pdf")
        self.assertEqual(item.destination, "Finance/inv.pdf")
        self.assertEqual(item.reason, "Invoice document")


class TestEnsureModelAvailable(unittest.TestCase):
    def test_succeeds_when_model_already_pulled(self) -> None:
        list_mock = MagicMock(
            return_value=_make_list_response(["qwen2.5:7b", "llama3.2:3b"])
        )
        pull_mock = MagicMock()

        with _patch_ollama(list_fn=list_mock, pull_fn=pull_mock):
            ensure_model_available("qwen2.5:7b")

        list_mock.assert_called_once()
        pull_mock.assert_not_called()

    def test_offers_to_pull_when_model_missing_and_user_confirms(self) -> None:
        list_mock = MagicMock(return_value=_make_list_response(["llama3.2:3b"]))
        pull_mock = MagicMock()
        create_mock = MagicMock()

        with (
            _patch_ollama(
                list_fn=list_mock, pull_fn=pull_mock, create_fn=create_mock
            ),
            patch("builtins.input", return_value="y"),
        ):
            ensure_model_available("qwen2.5:7b")

        self.assertTrue(
            pull_mock.called or create_mock.called,
            "Expected ollama.pull or ollama.create to be called after user confirms",
        )

    def test_aborts_when_model_missing_and_user_declines(self) -> None:
        list_mock = MagicMock(return_value=_make_list_response([]))
        pull_mock = MagicMock()

        with (
            _patch_ollama(list_fn=list_mock, pull_fn=pull_mock),
            patch("builtins.input", return_value="n"),
        ):
            with self.assertRaises((RuntimeError, SystemExit, ValueError)) as ctx:
                ensure_model_available("qwen2.5:7b")

        self.assertNotIsInstance(ctx.exception, NotImplementedError)
        list_mock.assert_called_once()
        pull_mock.assert_not_called()

    def test_raises_when_ollama_is_unreachable(self) -> None:
        list_mock = MagicMock(side_effect=ConnectionError("Connection refused"))

        with _patch_ollama(list_fn=list_mock):
            with self.assertRaises((ConnectionError, RuntimeError, SystemExit)) as ctx:
                ensure_model_available("qwen2.5:7b")

        self.assertNotIsInstance(ctx.exception, NotImplementedError)
        list_mock.assert_called_once()


class TestRunAgent(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "downloads"
        self.root.mkdir()
        (self.root / "invoice_raw.txt").write_text(
            "ACME Corp Invoice #882 Total $450", encoding="utf-8"
        )
        (self.root / "Finance").mkdir()
        (self.base / "secret.txt").write_text("outside secret", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_runs_react_loop_dispatches_tools_and_returns_plan_items(self) -> None:
        responses = [
            _make_chat_response(
                tool_calls=[
                    ("list_files", {}),
                    ("list_existing_folders", {}),
                ]
            ),
            _make_chat_response(
                tool_calls=[("peek_file", {"filename": "invoice_raw.txt"})]
            ),
            _make_chat_response(
                tool_calls=[
                    (
                        "submit_plan",
                        {
                            "items": [
                                {
                                    "source": "invoice_raw.txt",
                                    "destination": "Finance/acme-invoice-882.txt",
                                    "reason": "ACME invoice #882",
                                }
                            ]
                        },
                    )
                ]
            ),
        ]
        observed_calls: list[dict] = []

        def fake_chat(*args, **kwargs):
            # Snapshot messages at each turn before the agent mutates the list
            messages = list(kwargs.get("messages", []))
            observed_calls.append(
                {
                    "model": kwargs.get("model"),
                    "tools": kwargs.get("tools"),
                    "messages": [dict(m) if isinstance(m, dict) else m for m in messages],
                }
            )
            return responses[len(observed_calls) - 1]

        with _patch_ollama(chat_fn=fake_chat):
            plan = run_agent(self.root, model="qwen2.5:7b", limit=10, max_steps=6)

        self.assertEqual(len(observed_calls), 3)
        self.assertEqual(observed_calls[0]["model"], "qwen2.5:7b")
        self.assertTrue(observed_calls[0]["tools"])

        # Tool results from list_files / list_existing_folders / peek_file
        # must be fed back into the conversation before submit_plan
        final_messages_text = str(observed_calls[-1]["messages"])
        self.assertIn("invoice_raw.txt", final_messages_text)
        self.assertIn("Finance", final_messages_text)
        self.assertIn("ACME Corp Invoice #882", final_messages_text)

        self.assertEqual(
            plan,
            [
                PlanItem(
                    source="invoice_raw.txt",
                    destination="Finance/acme-invoice-882.txt",
                    reason="ACME invoice #882",
                )
            ],
        )

    def test_includes_user_instruction_in_messages(self) -> None:
        captured_messages: list = []

        def fake_chat(*args, **kwargs):
            captured_messages.extend(kwargs.get("messages", []))
            return _make_chat_response(
                tool_calls=[("submit_plan", {"items": []})]
            )

        instruction = "put tax PDFs in Finance/2026"
        with _patch_ollama(chat_fn=fake_chat):
            plan = run_agent(self.root, instruction=instruction)

        self.assertEqual(plan, [])
        self.assertIn(instruction, str(captured_messages))

    def test_stops_at_max_steps_without_infinite_loop(self) -> None:
        chat_mock = MagicMock(
            return_value=_make_chat_response(
                tool_calls=[("list_existing_folders", {})]
            )
        )

        with _patch_ollama(chat_fn=chat_mock):
            plan = run_agent(self.root, max_steps=3)

        self.assertLessEqual(chat_mock.call_count, 3)
        self.assertEqual(plan, [])

    def test_recovers_from_blocked_tool_call_and_continues_loop(self) -> None:
        responses = [
            _make_chat_response(
                tool_calls=[("peek_file", {"filename": "../secret.txt"})]
            ),
            _make_chat_response(
                tool_calls=[
                    (
                        "submit_plan",
                        {
                            "items": [
                                {
                                    "source": "invoice_raw.txt",
                                    "destination": "Finance/invoice_raw.txt",
                                    "reason": "Invoice file",
                                }
                            ]
                        },
                    )
                ]
            ),
        ]
        chat_mock = MagicMock(side_effect=responses)

        with _patch_ollama(chat_fn=chat_mock):
            plan = run_agent(self.root, max_steps=5)

        self.assertEqual(chat_mock.call_count, 2)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0].source, "invoice_raw.txt")

    def test_returns_empty_plan_when_model_stops_without_tool_calls(self) -> None:
        chat_mock = MagicMock(
            return_value=_make_chat_response(content="Everything is already organized.")
        )

        with _patch_ollama(chat_fn=chat_mock):
            plan = run_agent(self.root, max_steps=5)

        self.assertEqual(plan, [])
        self.assertLessEqual(chat_mock.call_count, 5)


if __name__ == "__main__":
    unittest.main()
