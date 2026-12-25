"""Breaking changes at the 1.0 boundary, using only disposable homes."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

import pytest

from harness_mux import cli, presence, rpc, runtime, state, transport
from harness_mux.config import ConfigUsageError
from harness_mux.nodes import NodeRegistry, NodeSpec


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("hmux_install", ROOT / "scripts/install.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith(("HMUX_", "CPR_")):
            monkeypatch.delenv(name)
    for name in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))


def test_only_workspace_and_hmux_are_packaged():
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert metadata["project"]["scripts"] == {
        "cantori": "harness_mux.cli:cantori", "hmux": "harness_mux.cli:main",
    }
    assert not (ROOT / "src/codex_provider_runtime").exists()


def test_existing_data_and_socket_paths_are_reused(tmp_path, monkeypatch):
    home = tmp_path / "codex"
    data = home / "provider-runtime"
    for name in ("inboxes", "mail", "cursors", "leases", "receipts", "sessions"):
        directory = data / name
        directory.mkdir(parents=True)
        (directory / "record").write_bytes(b"preserve")
    registry = data / "tunnels/registered-nodes.json"
    registry.parent.mkdir()
    registry.write_text('{"nodes":{"peer":{"target":"host"}}}', encoding="utf-8")
    base = tmp_path / "run"
    monkeypatch.setenv("HMUX_RUNTIME_DIR", str(base))
    rt = runtime.Runtime(home=home, require_binary=False)
    assert rt.state == rt.bus_dir == data
    assert NodeRegistry.load(home=home).get("peer").ephemeral_tunnel
    user = str(os.getuid() if hasattr(os, "getuid") else Path.home())
    assert rt.run == rt.legacy_run == base / ("cpr-" + state.key(str(home) + user)[:12])
    assert rt.doorbell_dir == base / ("cpr-b" + state.key(f"{data}\0{user}")[:12])
    ssh_user = user if hasattr(os, "getuid") else "u"
    assert Path(rpc._control_path_for(NodeSpec("peer", target="host"))).parent == base / f"cpr-ssh-{ssh_user}"
    assert [p.read_bytes() for p in data.glob("*/record")] == [b"preserve"] * 6


@pytest.mark.parametrize("command", ["hmux", ["python", "/opt/run.py"]])
def test_mirrored_command_is_read_only_and_warns(command, capsys):
    raw = {"remoteCpr": command, "remoteCommand": command}
    spec = NodeSpec.from_dict("peer", raw)
    assert spec.remote_command == command and "remoteCpr" not in spec.to_public_dict()
    assert "nodes.peer.remoteCpr is deprecated" in capsys.readouterr().err


@pytest.mark.parametrize("fields, key", [
    ({"remoteCpr": "hmux"}, "remoteCpr"),
    ({"remoteCpr": "hmux ", "remoteCommand": "hmux"}, "remoteCpr"),
    ({"remoteCpr": ["hmux"], "remoteCommand": "hmux"}, "remoteCpr"),
    ({"remoteCommand": " cpr "}, "remoteCommand"),
    ({"remoteCommand": ["cpr"]}, "remoteCommand"),
])
def test_invalid_remote_command_is_usage_error(fields, key, tmp_path, capsys):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"nodes": {"peer": {"target": "host", **fields}}}), encoding="utf-8")
    assert cli.main(["--config-file", str(cfg), "node", "list"]) == 2
    error = capsys.readouterr().err
    assert f"nodes.peer.{key}" in error and "remoteCommand" in error


@pytest.mark.parametrize("suffix", [
    "RUNTIME_DIR", "CODEX_BINARY", "FORCE_PROXY", "HARNESS", "INSTANCE_ID",
    "NODE_ID", "STATE_DIR", "CONFIG_FILE", "BUS_DIR", "BUS", "SOCKET_DIR", "DEFAULT_PROVIDER_MODE",
])
def test_retired_environment_never_discloses_values(monkeypatch, capsys, suffix):
    old, new = "CPR_" + suffix, "HMUX_" + suffix
    monkeypatch.setenv(old, "old-secret")
    with pytest.raises(ConfigUsageError) as caught:
        state.env_get(new)
    monkeypatch.setenv(new, "new-secret")
    assert state.env_get(new) == "new-secret"
    for message in (str(caught.value), capsys.readouterr().err):
        assert old in message and new in message and "secret" not in message


def test_runtime_and_identity_reject_old_env(tmp_path, monkeypatch, capsys):
    for suffix, read in (
        ("RUNTIME_DIR", lambda: runtime.Runtime(bus_only=True)),
        ("CODEX_BINARY", runtime.discover_binary),
        ("HARNESS", presence.infer_harness),
        ("INSTANCE_ID", lambda: presence.infer_instance_id("script", "host")),
    ):
        monkeypatch.setenv("CPR_" + suffix, "old-secret")
        with pytest.raises(ConfigUsageError, match="HMUX_" + suffix):
            read()
        monkeypatch.delenv("CPR_" + suffix)
    monkeypatch.setenv("CPR_NODE_ID", "old-secret")
    assert cli.main(["node", "list"]) == 2
    assert "old-secret" not in capsys.readouterr().err
    monkeypatch.setenv("HMUX_NODE_ID", "host")
    assert NodeRegistry.load().local_node_id == "host"
    monkeypatch.setenv("CPR_RUNTIME_DIR", "old-secret")
    monkeypatch.setenv("HMUX_RUNTIME_DIR", str(tmp_path))
    assert runtime.Runtime(bus_only=True).legacy_run.parent == tmp_path
    warning = capsys.readouterr().err
    assert "CPR_RUNTIME_DIR" in warning and "old-secret" not in warning


async def test_proxy_usage_error_survives_rpc_initialization(monkeypatch):
    monkeypatch.setenv("CPR_FORCE_PROXY", "old-secret")
    with pytest.raises(ConfigUsageError, match="HMUX_FORCE_PROXY"):
        async with transport.Rpc("unused", "unused"):
            pytest.fail("must fail before opening a connection")


def test_install_lock_excludes_both_generations(tmp_path):
    lock = tmp_path / ".codex-provider-runtime-install.lock"
    lock.write_text("old installer")
    with pytest.raises(installer.InstallError, match="lock exists"):
        with installer.install_lock(tmp_path):
            pytest.fail("acquired an occupied lock")
    assert lock.read_text() == "old installer"
    lock.unlink()
    with installer.install_lock(tmp_path):
        with pytest.raises(FileExistsError):
            lock.touch(exist_ok=False)
    assert not lock.exists()


@pytest.fixture(scope="module")
def install_source(tmp_path_factory):
    # The checkout itself may still have the retired directory name.
    source = tmp_path_factory.mktemp("source") / "harness-mux"
    installer.copy_source(ROOT, source)
    return source


@pytest.mark.parametrize("file, content", [
    ("BUILD_META.json", '{"version":"0.10.3"}'),
    ("pyproject.toml", '[project]\nversion="0.9.0rc1"'),
    ("BUILD_META.json", "unreadable metadata"),
    ("old-only.txt", "unknown"),
])
def test_install_refuses_before_any_target_writes(install_source, tmp_path, file, content, monkeypatch, capsys):
    first, second = tmp_path / "new home", tmp_path / "old"
    dest = second / "tool-sources/harness-mux"
    dest.mkdir(parents=True)
    (dest / file).write_text(content, encoding="utf-8")
    args = ["--source", str(install_source), "--codex-home", str(first), "--claude-home", str(second)]
    with monkeypatch.context() as guard:
        guard.setattr(Path, "mkdir", lambda *a, **kw: pytest.fail("mkdir before consent"))
        for name in ("install_lock", "copy_source", "install_dependencies"):
            guard.setattr(installer, name, lambda *a: pytest.fail("installer wrote before consent"))
        assert installer.main(args) == 2
    error = json.loads(capsys.readouterr().err)["error"]
    assert "Breaking" in error and "Retry" in error and "--claude-home" in error and "--accept-breaking" in error
    assert not first.exists() and list(dest.iterdir()) == [dest / file]
    assert installer.main([*args, "--accept-breaking", "--skip-deps"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["installed"][0]["backup"] is None
    assert (Path(result["installed"][1]["backup"]) / file).read_text() == content


def test_activation_rechecks_locked_destinations(install_source, tmp_path, monkeypatch):
    home = tmp_path / "codex"
    dest = home / "tool-sources/harness-mux"
    dest.mkdir(parents=True)
    stamp = dest / "BUILD_META.json"
    stamp.write_text('{"version":"1.0.0"}')

    def change_during_staging(stage, python):
        assert (dest.parent / state.INSTALL_LOCK_NAME).exists()
        stamp.write_text('{"version":"0.8.1"}')

    monkeypatch.setattr(installer, "install_dependencies", change_during_staging)
    with pytest.raises(installer.BreakingInstallError, match="0.8.1"):
        installer.install(install_source, home, None, target="codex")
    assert list(dest.parent.iterdir()) == [dest]
    assert json.loads(stamp.read_bytes())["version"] == "0.8.1"


def test_new_and_empty_destinations_need_no_confirmation(install_source, tmp_path):
    home = tmp_path / "codex"
    (home / "tool-sources/harness-mux").mkdir(parents=True)
    cmd = [sys.executable, "-I", "-B", str(install_source / "scripts/install.py"), "--skip-deps",
           "--codex-home", str(home), "--claude-home", str(tmp_path / "claude")]
    result = subprocess.run(cmd, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)["installed"]) == 2


def test_unreadable_installation_is_not_fresh(install_source, tmp_path, monkeypatch):
    home = tmp_path / "codex"
    dest = home / "tool-sources/harness-mux"
    dest.mkdir(parents=True)
    (dest / "existing").touch()
    original = Path.iterdir

    def unreadable(path):
        if path == dest:
            raise PermissionError
        return original(path)

    monkeypatch.setattr(Path, "iterdir", unreadable)
    with pytest.raises(installer.BreakingInstallError, match="--accept-breaking"):
        installer.install(install_source, home, None, target="codex")
    assert list(dest.parent.iterdir()) == [dest]


def test_no_retired_python_imports():
    import ast

    assert not (ROOT / "src/harness_mux/compat.py").exists()
    for directory in ("src", "scripts", "tests", "experiments"):
        for path in (ROOT / directory).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
                if isinstance(node, ast.ImportFrom):
                    modules = [node.module or "", *((node.module or "") + "." + a.name for a in node.names)]
                elif isinstance(node, ast.Import):
                    modules = [a.name for a in node.names]
                else:
                    continue
                for name in modules:
                    assert name.lstrip(".").split(".")[0] not in {"codex_provider_runtime", "compat"}, path
                    assert not name.startswith("harness_mux.compat"), path


@pytest.mark.parametrize("suffix", ["CONFIG_FILE", "STATE_DIR", "BUS_DIR", "NODE", "AGENT", "RUNTIME_DIR"])
def test_config_refuses_retired_env_before_write(tmp_path, monkeypatch, capsys, suffix):
    path = tmp_path / "settings.json"
    argv = ["--config-file", str(path), "config", "set", "--node-id", "peer"]
    monkeypatch.setenv("CPR_" + suffix, "old-secret")
    assert cli.main(argv) == 2 and not path.exists()
    error = capsys.readouterr().err
    assert "CPR_" + suffix in error and "old-secret" not in error
    monkeypatch.setenv("HMUX_" + suffix, "new-secret")
    assert cli.main(argv) == 0 and path.is_file()
    warning = capsys.readouterr().err
    assert "HMUX_" + suffix in warning and "secret" not in warning


def test_install_from_checkout_named_like_legacy_runtime(install_source, tmp_path):
    source = tmp_path / "codex-provider-runtime"
    installer.copy_source(install_source, source)
    home = tmp_path / "codex"
    result = subprocess.run([sys.executable, "-I", "-B", str(source / "scripts/install.py"),
                             "--target", "codex", "--codex-home", str(home), "--skip-deps"],
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert (home / "tool-sources/harness-mux/src/harness_mux/cli.py").is_file()
    legacy = tmp_path / "tool-sources" / source.name
    legacy.parent.mkdir()
    source.rename(legacy)
    with pytest.raises(installer.InstallError, match="legacy source"):
        installer.install(legacy, tmp_path / "other", None, target="codex", skip_deps=True)


@pytest.mark.parametrize("extra", [{}, {"remoteCommand": "other"}])
def test_install_config_migration_usage_error(install_source, tmp_path, extra):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"nodes": {"peer": {"target": "host", "remoteCpr": "old", **extra}}}))
    home = tmp_path / "new"
    result = subprocess.run([sys.executable, "-I", "-B", str(install_source / "scripts/install.py"),
                             "--target", "codex", "--codex-home", str(home), "--skip-deps",
                             "--state-dir", str(tmp_path / "state"), "--config-file", str(cfg)],
                            text=True, capture_output=True)
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stderr)["errorType"] == "ConfigUsageError"
    assert "remoteCpr" in result.stderr and not home.exists()


def test_install_invalid_state_dir_is_usage_error(install_source, tmp_path):
    home = tmp_path / "new"
    result = subprocess.run([sys.executable, "-I", "-B", "scripts/install.py", "--target", "codex",
                             "--codex-home", str(home), "--skip-deps", "--state-dir", "pyproject.toml"],
                            cwd=install_source, text=True, capture_output=True)
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stderr)["errorType"] == "ConfigUsageError"
    assert not home.exists()
