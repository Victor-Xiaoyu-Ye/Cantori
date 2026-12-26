"""Build the macOS updater and sign the desktop release feeds."""
from __future__ import annotations

import hashlib
import plistlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.request
from xml.etree import ElementTree as ET

import runtime


VERSION = "2.11.1"
SHA256 = "d1ab0b72bb04127d1bc3c530a65521a69399149c772d18937e4b5a18a73ade98"
ACCOUNT = "com.victorxiaoyuye.cantori.updates"
PUBLIC_KEY = "hX9KlxFbXFQcEr/voL3Kw0xDN317Q4TD0MkLItxft6g="
BUNDLE = "com.victorxiaoyuye.harnessmux"
RELEASES = "https://github.com/Victor-Xiaoyu-Ye/Cantori/releases"
NS = "http://www.andymatuschak.org/xml-namespaces/sparkle"
FEEDS = {"mac-arm64": "appcast-arm64.xml", "mac-x64": "appcast-x64.xml"}
WINDOWS_FEED = "update-win-x64.txt"


def prepare(work: Path, scratch: Path, offline: bool) -> Path:
    """Never link or execute tools from an unverified download or unpacked cache."""
    archive = work / "sparkle" / f"Sparkle-{VERSION}.tar.xz"
    if not archive.exists() and not offline:
        archive.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/sparkle-project/Sparkle/releases/download/{VERSION}/{archive.name}"
        part = scratch / archive.name
        with urllib.request.urlopen(url, timeout=120) as response, part.open("wb") as out:
            shutil.copyfileobj(response, out)
        runtime.verify(part, SHA256)
        part.replace(archive)
    runtime.verify(archive, SHA256)
    root = scratch / "sparkle"
    root.mkdir()
    subprocess.run(["/usr/bin/tar", "-xf", archive, "-C", root], check=True)
    return root


def configure(app: Path, target: str) -> None:
    # The Swift launcher is universal but the bundled interpreter is not.
    path = app / "Contents/Info.plist"
    info = plistlib.loads(path.read_bytes())
    if info["CFBundleIdentifier"] != BUNDLE:
        raise ValueError("App and update feed identifiers differ")
    info.update(
        SUFeedURL=f"{RELEASES}/latest/download/{FEEDS[target]}",
        SUPublicEDKey=PUBLIC_KEY,
        SUVerifyUpdateBeforeExtraction=True,
        SURequireSignedFeed=True,
        SURequireFeedBundleIdentifier=True,
        SUSignedFeedFailureExpirationInterval=0,
        SUAllowsPackageUpdates=False,
        # Leave SUEnableAutomaticChecks unset for Sparkle's opt-in prompt.
        SUAutomaticallyUpdate=True,
    )
    path.write_bytes(plistlib.dumps(info))


def appcast(dmg: Path, version: str, signature: str) -> bytes:
    ET.register_namespace("sparkle", NS)
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = "Cantori"
    ET.SubElement(channel, f"{{{NS}}}bundleIdentifier").text = BUNDLE
    item = ET.SubElement(channel, "item")
    ET.SubElement(item, "title").text = f"Cantori {version}"
    ET.SubElement(item, f"{{{NS}}}version").text = version
    ET.SubElement(item, f"{{{NS}}}shortVersionString").text = version
    ET.SubElement(item, f"{{{NS}}}minimumSystemVersion").text = "13.0"
    enclosure = ET.SubElement(item, "enclosure", type="application/octet-stream",
                              length=str(dmg.stat().st_size), url=f"{RELEASES}/download/v{version}/{dmg.name}")
    enclosure.set(f"{{{NS}}}edSignature", signature)
    ET.indent(rss)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True) + b"\n"


def verify_feed(root: Path, feed: Path, dmg: Path, version: str, signature: str) -> None:
    """Verify the signed bytes against the app's public key, without opening the Keychain."""
    body, _, trailer = feed.read_bytes().rpartition(b"<!-- sparkle-signatures:")
    match = re.fullmatch(rb"\s*edSignature: (\S+)\s+length: (\d+)\s*-->\s*", trailer)
    if not match or not body or len(body) != int(match[2]):
        raise ValueError("Invalid Sparkle feed signature envelope")
    verifier = Path(__file__).parent / "macos/verify.swift"
    subprocess.run(["xcrun", "swift", "-module-cache-path", root / "verify-cache", verifier,
                    PUBLIC_KEY, feed, str(len(body)), match[1].decode("ascii"), dmg, signature], check=True)
    if ET.tostring(ET.fromstring(body)) != ET.tostring(ET.fromstring(appcast(dmg, version, signature))):
        raise ValueError("Signed feed does not match its installer")


def windows_manifest(installer: Path, version: str) -> bytes:
    # Bind the platform, version, length and digest in one signed ASCII line.
    with installer.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return f"Cantori win-x64 {version} {installer.stat().st_size} {digest}\n".encode("ascii")


def sign(root: Path, output: Path, version: str) -> None:
    """Use the dedicated login Keychain item only in explicit release builds."""
    tools = root / "bin"
    key = subprocess.check_output([tools / "generate_keys", "--account", ACCOUNT, "-p"], text=True)
    if key.strip() != PUBLIC_KEY:
        raise ValueError("Release signing key does not match the app")
    signer = [tools / "sign_update", "--account", ACCOUNT]
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        for target, name in FEEDS.items():
            dmg = output / f"Cantori-{target}.dmg"
            signature = subprocess.check_output([*signer, "-p", dmg], text=True).strip()
            feed = Path(tmp) / name
            feed.write_bytes(appcast(dmg, version, signature))
            subprocess.run([*signer, feed], check=True)
            verify_feed(root, feed, dmg, version, signature)
        win = Path(tmp) / WINDOWS_FEED
        win.write_bytes(windows_manifest(output / "Cantori-win-x64-setup.exe", version))
        signature = subprocess.check_output([*signer, "-p", win], text=True).strip()
        subprocess.run(["xcrun", "swift", "-module-cache-path", root / "verify-cache",
                        Path(__file__).parent / "macos/verify.swift", PUBLIC_KEY, win, signature], check=True)
        with win.open("ab") as stream:
            stream.write(signature.encode("ascii") + b"\n")
        for name in [*FEEDS.values(), WINDOWS_FEED]:
            (Path(tmp) / name).replace(output / name)
