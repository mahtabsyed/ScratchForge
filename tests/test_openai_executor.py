"""OpenAI-compatible executor worker, driven by a fake chat.completions client."""

import json
from types import SimpleNamespace

from scratchforge.config import Settings
from scratchforge.executor import make_openai_worker
from scratchforge.memory import EventLog
from scratchforge.models import TaskBrief
from scratchforge.tools import Registry


def _msg(content=None, tool_calls=None):
    return SimpleNamespace(content=content, tool_calls=tool_calls)


def _resp(message, ptok=10, ctok=5):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message)],
        usage=SimpleNamespace(prompt_tokens=ptok, completion_tokens=ctok),
    )


def _toolcall(cid, name, args):
    return SimpleNamespace(id=cid, function=SimpleNamespace(name=name, arguments=json.dumps(args)))


class _Completions:
    def __init__(self, scripted):
        self._scripted = scripted
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        return self._scripted[len(self.calls) - 1]


class FakeOpenAI:
    """Mimics the OpenAI client surface used by make_openai_worker."""

    def __init__(self, scripted):
        self.chat = SimpleNamespace(completions=_Completions(scripted))


def test_openai_worker_reads_file_and_reports(tmp_path):
    (tmp_path / "a.txt").write_text("hello from file", encoding="utf-8")
    reg = Registry(tmp_path)
    log = EventLog(tmp_path / ".runs" / "r")
    settings = Settings(workspace_root=tmp_path, executor_model="test-model")

    scripted = [
        _resp(_msg(tool_calls=[_toolcall("c1", "read_file", {"path": "a.txt"})])),
        _resp(_msg(content="The file says hello from file.")),
    ]
    worker = make_openai_worker(FakeOpenAI(scripted), reg, settings, log)
    res = worker(TaskBrief(task_id="t1", title="read a", instruction="read a.txt", scope=["read_file"]))

    assert res.status == "done"
    assert "hello from file" in res.output
    assert res.evidence == ["a.txt"]
    assert res.tokens_in == 20 and res.tokens_out == 10  # summed across the two calls


def test_openai_worker_enforces_scope(tmp_path):
    """A tool call outside scope is denied by the registry; the worker still finishes."""
    reg = Registry(tmp_path)
    log = EventLog(tmp_path / ".runs" / "r2")
    settings = Settings(workspace_root=tmp_path, executor_model="test-model")

    scripted = [
        _resp(_msg(tool_calls=[_toolcall("c1", "read_file", {"path": "secret"})])),
        _resp(_msg(content="I was not allowed to read that.")),
    ]
    worker = make_openai_worker(FakeOpenAI(scripted), reg, settings, log)
    res = worker(TaskBrief(task_id="t1", title="x", instruction="y", scope=["list_dir"]))

    assert res.status == "done"
    assert res.evidence == []  # denied call contributes no evidence


def test_openai_tool_schema_shape(tmp_path):
    reg = Registry(tmp_path)
    tools = reg.openai_schemas_for(["read_file"])
    assert tools[0]["type"] == "function"
    assert tools[0]["function"]["name"] == "read_file"
    assert "parameters" in tools[0]["function"]
