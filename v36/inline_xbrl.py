"""Conservative Inline XBRL fact reader for SEC primary filing HTML.

This module extracts fact metadata and values without guessing financial meaning.
It deliberately returns candidate facts; issuer-specific concept mapping and
context validation are separate steps.
"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import re
from typing import Any


@dataclass(frozen=True)
class InlineXbrlFact:
    name: str
    context_ref: str
    unit_ref: str | None
    value: float | str
    is_numeric: bool
    scale: int
    sign: str | None
    decimals: str | None
    continued_at: str | None
    format: str | None


@dataclass(frozen=True)
class InlineXbrlContext:
    context_id: str
    identifier: str | None
    scheme: str | None
    start_date: str | None
    end_date: str | None
    instant: str | None
    dimensions: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class InlineXbrlDocument:
    facts: tuple[InlineXbrlFact, ...]
    contexts: dict[str, InlineXbrlContext]
    units: dict[str, str]
    continuation_count: int
    warnings: tuple[str, ...] = ()


def _local(tag: str) -> str:
    return tag.rsplit(":", 1)[-1].lower()


class _Parser(HTMLParser):
    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.html = html
        self.facts: list[InlineXbrlFact] = []
        self.contexts: dict[str, dict[str, Any]] = {}
        self.units: dict[str, list[str]] = {}
        self.continuations: dict[str, str] = {}
        self._continuation_next: dict[str, str | None] = {}
        self._stack: list[tuple[str, dict[str, str], list[str]]] = []
        self._fact_stack: list[dict[str, Any]] = []
        self._context_stack: list[str] = []
        self._unit_stack: list[str] = []
        self._continuation_stack: list[str] = []
        self._dimension_stack: list[dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs):
        attr = {str(k).lower(): (v or "") for k, v in attrs}
        local = _local(tag)
        if local == "context" and attr.get("id"):
            cid = attr["id"]
            self.contexts[cid] = {"identifier": None, "scheme": None,
                                  "start_date": None, "end_date": None, "instant": None,
                                  "dimensions": []}
            self._context_stack.append(cid)
        elif local in {"explicitmember", "typedmember"} and self._context_stack:
            self._dimension_stack.append({
                "context_id": self._context_stack[-1],
                "dimension": attr.get("dimension", ""),
                "kind": local,
                "text": [],
            })
        elif local == "unit" and attr.get("id"):
            uid = attr["id"]
            self.units[uid] = []
            self._unit_stack.append(uid)
        elif local == "continuation" and attr.get("id"):
            self._continuation_stack.append(attr["id"])
            self.continuations[attr["id"]] = ""
            self._continuation_next[attr["id"]] = attr.get("continuedat") or None
        elif local in {"nonfraction", "nonnumeric"}:
            numeric = local == "nonfraction"
            self._fact_stack.append({
                "name": attr.get("name", ""),
                "context_ref": attr.get("contextref", ""),
                "unit_ref": attr.get("unitref") or None,
                "numeric": numeric,
                "scale": int(attr.get("scale", "0") or "0") if (attr.get("scale", "0") or "0").lstrip("-").isdigit() else 0,
                "sign": attr.get("sign") or None,
                "decimals": attr.get("decimals") or None,
                "continued_at": attr.get("continuedat") or None,
                "format": attr.get("format") or None,
                "text": [],
            })
        if self._fact_stack:
            self._stack.append((tag, attr, self._fact_stack[-1]["text"]))
        elif self._continuation_stack:
            self._stack.append((tag, attr, []))
        elif self._context_stack:
            self._stack.append((tag, attr, []))
        elif self._unit_stack:
            self._stack.append((tag, attr, []))
        else:
            self._stack.append((tag, attr, []))

    def handle_endtag(self, tag: str):
        local = _local(tag)
        if self._stack:
            self._stack.pop()
        if local in {"nonfraction", "nonnumeric"} and self._fact_stack:
            raw = "".join(self._fact_stack.pop()["text"]).strip()
            # Fact object is built below from the saved attributes.
            # The active fact attributes are retained in a parallel pending list.
            self._finish_fact(raw)
        elif local in {"explicitmember", "typedmember"} and self._dimension_stack:
            member = self._dimension_stack.pop()
            value = "".join(member["text"]).strip()
            if member["dimension"] and value:
                self.contexts[member["context_id"]]["dimensions"].append(
                    (member["dimension"], value)
                )
        elif local == "context" and self._context_stack:
            self._context_stack.pop()
        elif local == "unit" and self._unit_stack:
            self._unit_stack.pop()
        elif local == "continuation" and self._continuation_stack:
            self._continuation_stack.pop()

    def _finish_fact(self, raw: str):
        pending = self._pending.pop()
        if pending["numeric"]:
            cleaned = raw.replace(",", "").replace("$", "").replace("€", "").replace("£", "").replace(" ", "")
            if cleaned.startswith("(") and cleaned.endswith(")"):
                cleaned = "-" + cleaned[1:-1]
            cleaned = re.sub(r"[^0-9eE+\-.]", "", cleaned)
            try:
                value = float(cleaned) * (10 ** pending["scale"])
            except (ValueError, OverflowError):
                return
            if pending["sign"] == "-":
                value = -abs(value)
        else:
            value = raw
        self.facts.append(InlineXbrlFact(
            name=pending["name"], context_ref=pending["context_ref"],
            unit_ref=pending["unit_ref"], value=value,
            is_numeric=pending["numeric"], scale=pending["scale"],
            sign=pending["sign"], decimals=pending["decimals"],
            continued_at=pending["continued_at"], format=pending["format"],
        ))

    def handle_data(self, data: str):
        if self._fact_stack:
            self._fact_stack[-1]["text"].append(data)
        if self._continuation_stack:
            self.continuations[self._continuation_stack[-1]] += data
        if self._dimension_stack:
            self._dimension_stack[-1]["text"].append(data)
        if self._context_stack:
            # Context child values are parsed by tracking the most recent local tag.
            if self._stack:
                child = _local(self._stack[-1][0])
                current = self.contexts[self._context_stack[-1]]
                if child == "identifier":
                    current["identifier"] = data.strip()
                    current["scheme"] = self._stack[-1][1].get("scheme")
                elif child in {"startdate", "enddate", "instant"}:
                    current[{"startdate":"start_date","enddate":"end_date","instant":"instant"}[child]] = data.strip()
        if self._unit_stack and self._stack:
            if _local(self._stack[-1][0]) == "measure":
                self.units[self._unit_stack[-1]].append(data.strip())

    def parse(self) -> InlineXbrlDocument:
        self._pending: list[dict[str, Any]] = []
        # Override start handler's fact open to save a copy for closing.
        original_start = self.handle_starttag
        def start(tag, attrs):
            before = len(self._fact_stack)
            original_start(tag, attrs)
            if len(self._fact_stack) > before:
                self._pending.append(dict(self._fact_stack[-1]))
        self.handle_starttag = start
        self.feed(self.html)
        # Resolve ix:continuation chains for non-numeric facts. Keep the
        # original continued_at reference as provenance and fail closed on
        # missing targets or cycles instead of silently truncating text.
        resolved_facts: list[InlineXbrlFact] = []
        warnings = ["RAW_INLINE_FACTS_ONLY_NO_SEMANTIC_MAPPING"]
        for fact in self.facts:
            if fact.is_numeric or not fact.continued_at:
                resolved_facts.append(fact)
                continue
            pieces = [str(fact.value)]
            target = fact.continued_at
            seen: set[str] = set()
            complete = True
            while target:
                if target in seen or target not in self.continuations:
                    complete = False
                    break
                seen.add(target)
                pieces.append(self.continuations[target])
                # Continuations may point to another continuation. The parser
                # stores text separately; chain pointers are retained below.
                target = self._continuation_next.get(target)
            if not complete:
                warnings.append("UNRESOLVED_OR_CYCLIC_CONTINUATION")
            resolved_facts.append(InlineXbrlFact(
                name=fact.name, context_ref=fact.context_ref,
                unit_ref=fact.unit_ref, value="".join(pieces),
                is_numeric=fact.is_numeric, scale=fact.scale, sign=fact.sign,
                decimals=fact.decimals, continued_at=fact.continued_at,
                format=fact.format,
            ))
        contexts = {
            key: InlineXbrlContext(
                context_id=key,
                identifier=value["identifier"], scheme=value["scheme"],
                start_date=value["start_date"], end_date=value["end_date"],
                instant=value["instant"],
                dimensions=tuple(value["dimensions"]),
            )
            for key, value in self.contexts.items()
        }
        units = {key: " * ".join(value) for key, value in self.units.items()}
        return InlineXbrlDocument(
            facts=tuple(resolved_facts), contexts=contexts, units=units,
            continuation_count=len(self.continuations),
            warnings=tuple(dict.fromkeys(warnings)),
        )


def parse_inline_xbrl(html: str) -> InlineXbrlDocument:
    if not isinstance(html, str) or not html.strip():
        raise ValueError("filing HTML must be a non-empty string")
    parser = _Parser(html)
    return parser.parse()
