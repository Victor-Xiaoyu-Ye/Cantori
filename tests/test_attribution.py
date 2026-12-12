"""External prompt policy, historical fingerprints and replay boundaries."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from harness_mux import attribution, cli, delivery, rpc
from harness_mux.config import ConfigUsageError
from harness_mux.drivers import detached
from harness_mux.nodes import NodeSpec
from harness_mux.runtime import RuntimeFailure
from harness_mux.state import atomic_json, key, read_json
from harness_mux.tasks import Tasks


@pytest.mark.parametrize("value", [
    None, True, 1, "", "From", "{sender}{sender}", "{{sender}}", "{sender!s}", "{sender.__class__}",
    "{sender}{tag}", "{sender}\n", "\r{sender}", "\t{sender}", "{sender}\x7f", "{sender}\u2028",
    "{sender}" + "x"*57,
])
def test_invalid_template(value):
    with pytest.raises(ConfigUsageError):
        attribution.validate_template(value)


def test_literal_only():
    template = "{sender}" + "x"*56
    attribution.validate_template(template)
    policy = attribution.Attribution("{sender}", "here", template, "minimal")
    assert attribution.wire_text(None, policy) is None
    assert attribution.wire_text("[From me]", policy) == template + "\n\n[From me]"


@pytest.mark.parametrize("args", [
    ["send", "--thread", "T", "--message", "raw"],
    ["--external", "--as", "a", "create"],
    ["--external", "--as", "a", "fork", "--thread", "T"],
    ["--external", "--as", "a", "resume", "--thread", "T", "--message", " "],
    ["queue", "update", "--thread", "T", "--request-id", "r", "--if-revision", "v", "--id", "Q",
     "--message", "raw"],
])
def test_override_requires_external_user_message(args):
    assert cli.main([*args, "--message-prefix", "none"]) == 2


@pytest.fixture
def local(tmp_path, monkeypatch):
    for k in ("HMUX_NODE", "CPR_NODE", "HMUX_AGENT", "CPR_AGENT"):
        monkeypatch.delenv(k, raising=False)
    rt = SimpleNamespace(state=tmp_path, node_id="here", message_prefix="none")
    tasks = Tasks(rt)
    tasks.resolve = AsyncMock(side_effect=lambda thread=None, *a, **kw: {"id": thread, "modelProvider": "p"})
    tasks.create = AsyncMock(return_value={"threadId": "T", "provider": "p"})
    tasks.resume = AsyncMock(return_value={"threadId": "T", "provider": "p"})
    tasks.send = AsyncMock(return_value={"turnId": "U"})
    tasks.launch_watcher = Mock(return_value={})
    monkeypatch.setattr(cli, "Runtime", lambda *a, **kw: rt)
    monkeypatch.setattr(cli, "Tasks", lambda runtime: tasks)
    monkeypatch.setattr(rpc, "Runtime", cli.Runtime)
    monkeypatch.setattr(rpc, "Tasks", cli.Tasks)
    tasks.path = lambda rid: tmp_path / "receipts" / (key(rid) + ".json")
    return tasks


async def run(*args):
    return await cli.run(cli.parser().parse_args(args))


# Captured on 2398380, including the original Unicode serialization and local service_tier spelling.
@pytest.mark.parametrize("op,digest", [
    ("create", "93bc3143496d5571ca278d559f879bcef8021a6e39757fb1dadca0366427ee24"),
    ("fork", "eaf204ebbfa84ab1fd3ec4248281f701e2edbb98d2bcf11005b4379d82627fa7"),
    ("resume", "267bfa195389fd302af280171db57a85fcc7481679952760afa7eff62103fd18"),
    ("send", "e16eb9320c363682ea73c0b32011eb520253b0aab56ceb93d6d6e18ae836cc07"),
])
async def test_local_golden(local, op, digest):
    target = [] if op == "create" else ["--thread", "T"]
    extra = ["--service-tier", "fast"] if op == "send" else []
    await run(op, *target, *extra, "--message", "你好", "--request-id", "R")
    assert read_json(local.path("R"))["fingerprint"] == digest
    if op != "send":
        assert read_json(local.path("R:send"))["fingerprint"] == (
            "d3b56a0c570cce34162511cca15e39d67f3d2480773b4ae82c0c3aaa98176781")


@pytest.mark.parametrize("route", ["local", "native", "driver"])
@pytest.mark.parametrize("default,override,header", [
    ("none", None, ""), ("minimal", None, "[From alice]\n\n"),
    ("<{sender}>", None, "<alice>\n\n"), ("minimal", "none", ""),
    ("none", "minimal", "[From alice]\n\n"), ("minimal", "@{sender}", "@alice\n\n"),
])
async def test_render_once_after_replay_check(local, tmp_path, monkeypatch, route, default, override, header):
    raw = "[From alice]\n\n你好\n\nmore"
    local.runtime.message_prefix = default
    spawn = Mock(return_value={"accepted": True})
    monkeypatch.setattr(detached, "spawn_detached_turn", spawn)
    monkeypatch.setattr(detached.DetachedCliDriver, "require_binary", lambda self: "fixture")
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"attribution": {"messagePrefix": default}}))
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("[From alice]\n\n你好\n", encoding="utf-8")

    async def submit():
        if route == "local":
            flags = [] if override is None else ["--message-prefix", override]
            return await run("--external", "--as", "alice", "send", "--thread", "T", "--request-id", "R",
                             "--message-file", str(prompt), "--message", "more", *flags)
        args = {"configFile": str(config), "stateDir": str(tmp_path), "message": raw}
        if route == "driver":
            args.update(harness="claude")
            op = "driver.create"
        else:
            args.update(thread="T")
            op = "send"
        if override is not None:
            args["messagePrefix"] = override
            op, args = rpc.strict_request(op, args, {"sessionOrganizationV1"})
        return await rpc.dispatch_rpc_request({"protoVersion": 1, "op": op, "args": args, "external": True,
                                               "requestId": "R", "sender": "alice", "originNode": "here"})

    await submit()
    local.runtime.message_prefix = "changed {sender}"
    config.write_text(json.dumps({"attribution": {"messagePrefix": "changed {sender}"}}))
    def unexpected(*a):
        pytest.fail("rendered on replay")

    monkeypatch.setattr(delivery, "wire_text", unexpected)
    monkeypatch.setattr(detached, "wire_text", unexpected)
    replay = await submit()
    if route == "driver":
        assert replay["idempotent"] and spawn.call_count == 1
        assert spawn.call_args.kwargs["prompt"] == header + raw
    else:
        assert replay["reusedReceipt"] and local.send.await_count == 1
        assert local.send.await_args.args[1] == header + raw


async def test_external_identity_and_reply_to(local):
    args = ["--external", "--as", "alice", "send", "--request-id", "R", "--thread", "T",
            "--message", "raw", "--reply-to", "D"]
    await run(*args)
    record = read_json(local.path("R"))
    assert record["receiptVersion"] == 1
    assert record["attribution"] == {"v": 1, "external": True, "actor": "alice", "originNode": "here",
                                     "prefixMode": None, "replyTo": "D"}
    for changed in [args[:-2], [*args[:-1], "E"], [*args, "--message-prefix", "none"],
                    *[[new if value == old else value for value in args]
                      for old, new in [("alice", "bob"), ("T", "T2"), ("raw", "different")]]]:
        with pytest.raises(RuntimeFailure, match="different operation"):
            await run(*changed)
    local.runtime.node_id = "other"
    with pytest.raises(RuntimeFailure, match="different operation"):
        await run(*args)
    local.send.assert_awaited_once()
    local.launch_watcher.assert_called_once()


@pytest.mark.parametrize("version", [None, True, "1", 0])
def test_old_receipt_before_watcher(local, version, capsys):
    record = {"requestId": "old", "fingerprint": "old", "state": "succeeded", "result": {"turnId": "U"}}
    if version is not None:
        record["receiptVersion"] = version
    atomic_json(local.path("old"), record)
    before = local.path("old").read_bytes()
    assert cli.main(["--external", "--as", "alice", "send", "--thread", "T", "--request-id", "old",
                     "--message", "raw", "--reply-to", "D"]) == 2
    assert "legacy 0.x external receipt" in capsys.readouterr().err
    assert local.path("old").read_bytes() == before
    local.launch_watcher.assert_not_called()
    local.send.assert_not_awaited()


def test_recovery_fields_survive_stdio_and_cli(monkeypatch, capsys):
    import io

    recovery = {"status": "delivery_unknown", "requestId": "R", "retryable": False, "threadId": "T",
                "manifest": "/private/state/manifest.json", "batchRequestId": "B", "recoveryHint": "check batch B"}
    monkeypatch.setattr(rpc, "dispatch_rpc_request", AsyncMock(return_value={**recovery, "private": "secret"}))
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(b'{"requestId":"R"}\n')))
    assert cli.main(["rpc"]) == 7
    frame = capsys.readouterr().out.encode()
    transport = rpc.SshTransport(NodeSpec("lab"))
    with pytest.raises(rpc.RemoteRpcError) as caught:
        transport._parse_response(frame, b"", 7, mutating=True, request_id="R")
    monkeypatch.setattr(cli, "run", AsyncMock(side_effect=caught.value))
    assert cli.main(["list"]) == 7
    result = json.loads(capsys.readouterr().err)
    assert result == {**recovery, "node": "lab", "errorType": "CodexDeliveryUnknown",
                      "error": "Check delivery before acting"}
    bad = {**json.loads(frame), "manifest": [], "threadId": "T\n", "recoveryHint": {}, "batchRequestId": 2}
    for rid in ("R", "wrong"):
        with pytest.raises(rpc.RemoteRpcError) as caught:
            transport._parse_response(json.dumps(bad).encode(), b"", 7, mutating=True, request_id=rid)
        assert caught.value.recovery == ({"requestId": "R", "status": "delivery_unknown", "retryable": False}
                                         if rid == "R" else {})


async def test_reply_selector_cannot_retarget_watcher(local):
    args = ["--external", "--as", "alice", "send", "--request-id", "R", "--thread", "T",
            "--message", "raw", "--reply-to", "last"]
    for target in ("D", "E"):
        local.resolve.side_effect = lambda thread, *a, **kw: {"id": target if thread == "last" else thread,
                                                             "modelProvider": "p"}
        if target == "D":
            await run(*args)
        else:
            with pytest.raises(RuntimeFailure, match="different operation"):
                await run(*args)
    local.launch_watcher.assert_called_once()
    local.send.assert_awaited_once()


@pytest.mark.parametrize("op", ["create", "fork", "resume"])
async def test_local_orphan_send_receipt_blocks_replay(local, op):
    target = [] if op == "create" else ["--thread", "T"]
    args = ["--external", "--as", "alice", op, *target, "--message", "raw", "--request-id", "R"]
    await run(*args)
    local.path("R").unlink()
    before = local.path("R:send").read_bytes()
    local.create.return_value = {"threadId": "T2", "provider": "p"}
    with pytest.raises(ConfigUsageError, match="R:send"):
        await run(*args)
    assert local.create.await_count + local.resume.await_count == 1
    assert local.send.await_count == 1 and not local.path("R").exists()
    assert local.path("R:send").read_bytes() == before
