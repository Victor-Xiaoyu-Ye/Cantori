"""Build-side Sparkle checks. These tests never access the network or Keychain."""
import base64
from pathlib import Path
import plistlib
from xml.etree import ElementTree as ET

import pytest


@pytest.fixture
def updates(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "desktop"))
    import sparkle
    return sparkle


@pytest.mark.parametrize("arch", ["arm64", "x64"])
def test_architecture_and_trust_policy(tmp_path, updates, arch):
    target = f"mac-{arch}"
    path = tmp_path / "Contents/Info.plist"
    path.parent.mkdir()
    path.write_bytes(plistlib.dumps({"CFBundleIdentifier": updates.BUNDLE, "CFBundleVersion": "2.3.4"}))
    updates.configure(tmp_path, target)
    info = plistlib.loads(path.read_bytes())
    assert info["CFBundleVersion"] == "2.3.4"
    assert info["SUFeedURL"] == f"{updates.RELEASES}/latest/download/appcast-{arch}.xml"
    assert len(base64.b64decode(info["SUPublicEDKey"], validate=True)) == 32
    assert "SUEnableAutomaticChecks" not in info  # Sparkle asks before checking.
    assert info["SUAutomaticallyUpdate"] is True
    assert info["SURequireSignedFeed"] and info["SUVerifyUpdateBeforeExtraction"]
    assert info["SURequireFeedBundleIdentifier"]
    assert info["SUSignedFeedFailureExpirationInterval"] == 0
    assert not info["SUAllowsPackageUpdates"]
    dmg = tmp_path / f"Cantori-{target}.dmg"
    dmg.write_bytes(b"mock dmg")
    channel = ET.fromstring(updates.appcast(dmg, "2.3.4", "signature")).find("channel")
    assert channel.findtext("{*}bundleIdentifier") == info["CFBundleIdentifier"]
    assert channel.findtext("item/{*}version") == "2.3.4"
    meta = channel.find("item/enclosure").attrib
    assert meta["url"] == f"{updates.RELEASES}/download/v2.3.4/{dmg.name}"
    assert meta["length"] == str(dmg.stat().st_size)
    assert meta[f"{{{updates.NS}}}edSignature"] == "signature"


def test_unverified_framework_is_not_extracted(tmp_path, updates):
    cache = tmp_path / "sparkle"
    cache.mkdir()
    (cache / f"Sparkle-{updates.VERSION}.tar.xz").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        updates.prepare(tmp_path, tmp_path / "scratch", True)


def test_wrong_key_never_publishes_feeds(tmp_path, updates, monkeypatch):
    monkeypatch.setattr(updates.subprocess, "check_output", lambda *args, **kwargs: "other")
    with pytest.raises(ValueError, match="key does not match"):
        updates.sign(tmp_path, tmp_path, "2.3.4")
    assert not list(tmp_path.iterdir())


def test_feed_envelope_and_package_binding(tmp_path, updates, monkeypatch):
    dmg = tmp_path / "Cantori-mac-arm64.dmg"
    dmg.write_bytes(b"image")
    feed = tmp_path / "appcast-arm64.xml"
    body = updates.appcast(dmg, "2.3.4", "mockSignature")
    calls = []
    # No Swift toolchain needed to exercise the release metadata checks.
    monkeypatch.setattr(updates.subprocess, "run", lambda args, check: calls.append(args))
    for malformed in (body, body + b"<!-- sparkle-signatures:\nedSignature: bad\nlength: 0\n-->"):
        feed.write_bytes(malformed)
        with pytest.raises(ValueError, match="envelope"):
            updates.verify_feed(tmp_path, feed, dmg, "2.3.4", "mockSignature")
    assert not calls
    trailer = f"<!-- sparkle-signatures:\nedSignature: mockFeed\nlength: {len(body)}\n-->\n"
    feed.write_bytes(body + trailer.encode())
    updates.verify_feed(tmp_path, feed, dmg, "2.3.4", "mockSignature")
    assert calls[0][-6:] == [updates.PUBLIC_KEY, feed, str(len(body)), "mockFeed", dmg, "mockSignature"]
    with pytest.raises(ValueError, match="match its installer"):
        updates.verify_feed(tmp_path, feed, dmg, "2.3.5", "mockSignature")
