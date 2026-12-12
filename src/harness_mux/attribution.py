"""External request identity and execution-node prompt rendering."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import re
import unicodedata

from .config import ConfigUsageError


def add_parser(parser):
    parser.add_argument("--message-prefix", default=argparse.SUPPRESS,
                        help="External messages only: none, minimal, or a one-line template containing {sender}")


def validate_template(value, *, title=False):
    field = "organization.nativeTitlePrefix" if title else "attribution.messagePrefix"
    if (not isinstance(value, str) or len(value) > 64
            or any(unicodedata.category(ch) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for ch in value)):
        raise ConfigUsageError(f"{field} must be a printable single line of at most 64 characters")
    if not title and value in ("none", "minimal"):
        return
    rest = re.sub(r"\{(?:sender|tag)\}", "", value) if title else value.replace("{sender}", "")
    if not title and value.count("{sender}") != 1:
        raise ConfigUsageError(f"{field} requires none, minimal, or exactly one {{sender}}")
    if "{" in rest or "}" in rest:
        raise ConfigUsageError(f"Unexpected braces in {field}")


def validate_override(value, external, message):
    if external is not True or not isinstance(message, str) or not message.strip():
        raise ConfigUsageError("--message-prefix requires --external and a message")
    validate_template(value)


@dataclass(frozen=True)
class Attribution:
    actor: str
    origin_node: str | None
    override: str | None
    default: str
    reply_to: str | None = None
    reply_thread_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.actor, str) or not self.actor.strip() or not self.actor.isprintable():
            raise ConfigUsageError("External writes require a printable --as or --sender")


def fingerprint_fields(attribution):
    if attribution is None:
        return {}
    intent = {"v": 1, "external": True, "actor": attribution.actor,
              "originNode": attribution.origin_node, "prefixMode": attribution.override}
    if attribution.reply_to is not None:
        intent["replyTo"] = attribution.reply_to
        if attribution.reply_thread_id and attribution.reply_thread_id != attribution.reply_to:
            intent["replyThreadId"] = attribution.reply_thread_id
    return {"attribution": intent}


def wire_text(message, attribution):
    if message is None or attribution is None:
        return message
    mode = attribution.override if attribution.override is not None else attribution.default
    if mode == "none":
        return message
    template = "[From {sender}]" if mode == "minimal" else mode
    return template.replace("{sender}", attribution.actor) + "\n\n" + message


def receipt_fields(description):
    if "attribution" not in description:
        return {}
    return {"receiptVersion": 1, "external": True, "attribution": description["attribution"]}


def check_legacy(receipt, external):
    # 0.x stored only a digest, so a retry marked external cannot safely adopt an unversioned ID.
    if receipt and (external or receipt.get("external") is True):
        version = receipt.get("receiptVersion")
        if type(version) is not int or version != 1:
            raise ConfigUsageError("Cannot replay a legacy 0.x external receipt. Check the original task first.")
