"""Cantori shares the existing local workspace and driver entry points."""
from importlib.resources import files
import xml.etree.ElementTree as ET

import pytest

from harness_mux import __version__, cli, web


def test_launcher_and_cli_share_the_same_web_action(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(web, 'serve', lambda args: calls.append(vars(args)) or 0)
    assert cli.cantori([]) == 0
    assert cli.main(['web']) == 0
    assert calls[0] == calls[1]
    assert cli.cantori(['web', '--no-open']) == 0
    assert calls[-1]['no_open'] is True
    with pytest.raises(SystemExit) as result:
        cli.cantori(['--version'])
    assert result.value.code == 0
    assert capsys.readouterr().out.strip() == f'Cantori {__version__}'


def test_agent_glyphs_use_one_ink_and_no_background():
    for name in ('codex', 'claude', 'agy', 'dsh', 'pi', 'opencode', 'gemini-cli',
                 'cursor', 'copilot', 'qwen', 'droid'):
        filename, mime = web.ASSETS['/' + name + '.svg']
        assert mime == 'image/svg+xml'
        root = ET.fromstring(files(web).joinpath(filename).read_bytes())
        assert root.get('viewBox') == '0 0 24 24'
        assert root.get('fill') == 'none' and root.get('stroke') == 'currentColor'
        assert all(node.get('fill', 'none') == 'none' for node in root.iter())
        assert all(node.get('stroke', 'currentColor') == 'currentColor' for node in root.iter())
