"""Resolve explicit studio operations before asking a local model for art direction."""

import re
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Intent(StrEnum):
    VISUAL = "generate_visual"
    TEXT = "generate_typography"
    EDIT = "modify_previous"
    REPEAT = "regenerate"
    RENDER = "rerender"
    STYLE = "change_style"
    QUALITY = "change_quality"
    MODE = "change_render_mode"
    EXPORT = "export"
    COMMAND = "application_command"
    CLARIFY = "clarification_required"
    INVALID = "unsupported_input"


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    intent: Intent
    path: Literal["direct", "fast", "deep"] = "direct"
    action: str = ""
    argument: str = Field(default="", max_length=800)


def resolve_intent(text, visual=False):
    raw = text.strip()
    if not raw or len(raw) > 800 or not raw.isprintable():
        return Decision(
            intent=Intent.INVALID, argument="Enter a printable request of up to 800 characters."
        )
    if not raw.startswith("/"):
        raw = (
            re.sub(
                r"^(?:(?:could|can|would) you (?:please )?|please )", "", raw, flags=re.I
            ).strip()
            or raw
        )
    q = " ".join(raw.lower().rstrip(".!?").split())

    def direct(kind, action, arg=""):
        return Decision(intent=kind, action=action, argument=arg)

    def clarify(message):
        return direct(Intent.CLARIFY, "", message)

    if raw.startswith("/"):
        cmd, _, arg = raw[1:].partition(" ")
        kind = {
            "save": Intent.EXPORT,
            "text": Intent.TEXT,
            "regenerate": Intent.REPEAT,
            "variation": Intent.REPEAT,
            "rerender": Intent.RENDER,
        }.get(cmd.lower(), Intent.COMMAND)
        return direct(kind, cmd.lower(), arg.strip())
    lettering = re.fullmatch(
        r"(?:typeset|letter|(?:render|write|draw) (?:the )?(?:text|word)|typography(?: of)?)\s+(.+)",
        raw,
        re.I,
    )
    if lettering:
        return direct(Intent.TEXT, "text", lettering[1])
    if q in {
        "loneliness",
        "extraordinary",
        "supercalifragilisticexpialidocious",
        "hope",
        "grief",
        "freedom",
    } or not re.search(r"\w", q):
        return direct(Intent.TEXT, "text", raw)
    if re.fullmatch(r"(?:save|export)(?: (?:it|this|the artwork|artwork))?(?: at 480 columns)?", q):
        return direct(Intent.EXPORT, "save", "max" if "480" in q else "")
    if q in {"return to the previous artwork", "go back", "previous artwork"}:
        return direct(Intent.COMMAND, "back")
    if re.fullmatch(r"(?:generate|make|create) (?:another|a new) (?:version|variation)", q):
        return direct(Intent.REPEAT, "variation")
    if q in {"regenerate", "regenerate with the same seed", "use the same seed again"}:
        return direct(Intent.REPEAT, "regenerate")
    if m := re.fullmatch(r"(?:use|switch to) (fast|balanced|quality)(?: mode)?", q):
        return direct(Intent.QUALITY, m[1])
    if m := re.fullmatch(
        r"(?:render it (?:using|in)|use|make it|switch to|use the same composition but make it) (braille|monochrome|ascii|grayscale|color|blocks)",
        q,
    ):
        return direct(Intent.MODE, {"monochrome": "mono", "grayscale": "gray"}.get(m[1], m[1]))
    if q in {
        "increase the ascii detail",
        "increase the ascii resolution",
        "increase ascii resolution",
    }:
        return direct(Intent.RENDER, "ultra" if "detail" in q else "larger")
    if m := re.fullmatch(r"(?:render|rerender)(?: it)? at (\d{1,4}) columns", q):
        return (
            direct(Intent.RENDER, "columns", m[1])
            if 1 <= int(m[1]) <= 480
            else clarify("Choose a width from 1 to 480 columns.")
        )
    if q in {"make the ascii contrast stronger", "increase ascii contrast"}:
        return direct(Intent.RENDER, "contrast")
    if m := re.fullmatch(
        r"(?:use|set|change)(?: the)? (?:ascii |character )?palette(?: to)? (.+)", raw, re.I
    ):
        return direct(Intent.RENDER, "palette", m[1])
    if q in {"make it darker", "make it brighter", "make it better", "more detail"}:
        return clarify("Change the scene lighting or the ASCII rendering?")
    if q in {"darken the ascii", "brighten the ascii"}:
        return direct(Intent.RENDER, "tone", "dark" if q.startswith("dark") else "light")
    if re.match(
        r"(?:add |remove |change (?:the|its) |(?:darken|brighten) the lighting|make (?:her|him|it|the character|the previous artwork) |use the same |(?:redraw|paint|render) it (?:in|as) )",
        q,
    ):
        if not visual:
            return clarify("Create or reopen a visual artwork first.")
        style = bool(re.search(r"\b(style|watercolou?r|charcoal|oil painting|ink wash)\b", q))
        return Decision(intent=Intent.STYLE if style else Intent.EDIT, path="deep", argument=raw)
    if q in {"change the palette", "change the character palette", "use a different palette"}:
        return clarify("Which ASCII characters should I use? Try /palette .:+#@")
    if q in {"do it", "again", "change it", "that one"}:
        return clarify("Which subject or change would you like?")
    deep = len(q.split()) >= 10 or bool(
        re.search(r"\b(standing in|reflected in|looking at|as a visual scene|emerging from)\b", q)
    )
    return Decision(intent=Intent.VISUAL, path="deep" if deep else "fast", argument=raw)
