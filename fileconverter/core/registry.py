"""Converter base class, the conversion graph and route planning.

Every converter declares *edges* (source format -> target format, with a cost that
reflects quality/speed). A conversion request is satisfied by the cheapest *route*
through the graph: usually a single edge, sometimes a short chain through a "hub"
format such as PDF or HTML (e.g. Markdown -> HTML -> DOCX). When the best route fails
at runtime the engine automatically falls back to the next best one.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from .errors import ConversionCancelled
from .formats import FORMATS, CATEGORIES
from .options import Options

log = logging.getLogger("fileconverter")

ProgressCallback = Callable[[float | None, str | None], None]


class JobContext:
    """Passed to converters: options, progress reporting, cancellation and warnings."""

    def __init__(
        self,
        options: Options,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
        start: float = 0.0,
        end: float = 1.0,
        warnings: list[str] | None = None,
        source_path: Path | None = None,
    ):
        self.options = options
        self._cb = progress_cb
        self.cancel_event = cancel_event or threading.Event()
        self._start = start
        self._end = end
        self.warnings = warnings if warnings is not None else []
        self.source_path = source_path  # the user's original file (for resolving relative links)

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def check(self) -> None:
        if self.cancel_event.is_set():
            raise ConversionCancelled()

    def progress(self, fraction: float | None = None, message: str | None = None) -> None:
        self.check()
        if self._cb is None:
            return
        overall = None
        if fraction is not None:
            fraction = max(0.0, min(1.0, float(fraction)))
            overall = self._start + (self._end - self._start) * fraction
        try:
            self._cb(overall, message)
        except Exception:  # never let a UI callback break a conversion
            log.debug("progress callback failed", exc_info=True)

    def sub(self, a: float, b: float) -> "JobContext":
        span = self._end - self._start
        return JobContext(
            self.options,
            self._cb,
            self.cancel_event,
            self._start + span * a,
            self._start + span * b,
            self.warnings,
            self.source_path,
        )

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)


class Converter:
    """Base class. Subclasses implement edges() and convert()."""

    name: str = "Built-in"
    kind: str = "builtin"  # builtin | office | libreoffice

    def is_available(self) -> bool:
        return True

    def edges(self) -> Iterable[tuple[str, str, float]]:
        return []

    def convert(self, src: Path, dst: Path, src_fmt: str, dst_fmt: str, ctx: JobContext) -> list[Path]:
        """Convert ``src`` to ``dst``. Return the list of files produced.

        Converters that produce several files (e.g. one image per PDF page) write them next
        to ``dst`` using ``dst.stem`` as a prefix and return all of them.
        """
        raise NotImplementedError


def matrix(inputs: Iterable[str], outputs: Iterable[str], cost: float = 1.0) -> list[tuple[str, str, float]]:
    outs = list(outputs)
    return [(i, o, cost) for i in inputs for o in outs if i != o]


@dataclass(frozen=True)
class Edge:
    converter: Converter
    src: str
    dst: str
    cost: float


@dataclass
class Route:
    edges: list[Edge] = field(default_factory=list)

    @property
    def cost(self) -> float:
        hubs = sum(HUB_PENALTY.get(e.dst, 0.0) for e in self.edges[:-1])
        return sum(e.cost for e in self.edges) + hubs

    def describe(self) -> str:
        parts = [FORMATS[self.edges[0].src].display]
        for e in self.edges:
            parts.append(f"{FORMATS[e.dst].display} ({e.converter.name})")
        return " → ".join(parts)


# Formats that may be used as intermediate steps of a multi-step route.
HUBS = {"pdf", "html", "docx", "png", "xlsx", "txt"}
# Extra cost when a route passes through a hub (text-only hubs lose formatting).
HUB_PENALTY = {"txt": 6.0, "png": 1.0, "xlsx": 0.5, "pdf": 0.5, "html": 0.2, "docx": 0.5}

COMMON_IMAGES = {"png", "jpg", "webp", "tiff", "bmp", "gif"}
DOC_TARGETS = {"pdf", "docx", "doc", "odt", "rtf", "txt", "md", "html", "xps", "epub"}


def chain_allowed(src: str, dst: str) -> bool:
    """Multi-step routes are only offered between related kinds of files.

    Direct conversions are always allowed; this only limits what can be reached through
    intermediate formats, so the format picker stays free of odd choices (e.g. JPG -> SVG).
    """
    cs, cd = FORMATS[src].category, FORMATS[dst].category
    if src == "cbz":  # comic book archives contain only pictures
        return dst in COMMON_IMAGES or dst == "epub"
    if cs == "document":
        return dst in DOC_TARGETS or dst in COMMON_IMAGES or dst in ("xlsx", "csv")
    if cs == "presentation":
        return (dst in DOC_TARGETS and dst != "epub") or dst in COMMON_IMAGES or cd == "presentation"
    if cs == "spreadsheet":
        return cd in ("spreadsheet", "data") or dst in ("pdf", "html", "md", "docx", "txt") or dst in COMMON_IMAGES
    if cs == "data":
        return cd in ("spreadsheet", "data") or dst in ("pdf", "html", "md")
    if cs == "ebook":
        return dst in DOC_TARGETS or dst in COMMON_IMAGES or cd == "ebook"
    # images, audio, video, archives and fonts are always converted directly
    return False


class Registry:
    def __init__(self) -> None:
        self._converters: list[Converter] = []
        self._lock = threading.Lock()
        self._graph: dict[str, list[Edge]] | None = None
        self._outputs_cache: dict[tuple[str, str], list[str]] = {}

    # ---- registration --------------------------------------------------------
    def register(self, converter: Converter) -> None:
        with self._lock:
            self._converters.append(converter)
            self._graph = None
            self._outputs_cache.clear()

    def converters(self) -> list[Converter]:
        return list(self._converters)

    def refresh(self) -> None:
        with self._lock:
            self._graph = None
            self._outputs_cache.clear()

    def _build_graph(self) -> dict[str, list[Edge]]:
        graph: dict[str, list[Edge]] = {}
        for conv in self._converters:
            try:
                if not conv.is_available():
                    continue
                edges = list(conv.edges())
            except Exception:
                log.exception("converter %s failed to report edges", conv.name)
                continue
            for src, dst, cost in edges:
                if src not in FORMATS or dst not in FORMATS:
                    log.warning("%s declares unknown format %s->%s", conv.name, src, dst)
                    continue
                graph.setdefault(src, []).append(Edge(conv, src, dst, float(cost)))
        return graph

    def graph(self) -> dict[str, list[Edge]]:
        with self._lock:
            if self._graph is None:
                self._graph = self._build_graph()
            return self._graph

    # ---- planning --------------------------------------------------------------
    @staticmethod
    def _edge_cost(edge: Edge, engine: str) -> float | None:
        kind = edge.converter.kind
        if engine == "builtin" and kind in ("office", "libreoffice"):
            return None
        if engine == "office" and kind == "libreoffice":
            return edge.cost + 5
        if engine == "libreoffice" and kind == "office":
            return edge.cost + 5
        if engine == "libreoffice" and kind == "libreoffice":
            return max(0.1, edge.cost - 1.5)
        return edge.cost

    def find_routes(self, src: str, dst: str, engine: str = "auto", max_steps: int = 3, limit: int = 3) -> list[Route]:
        graph = self.graph()
        found: list[tuple[float, int, list[Edge]]] = []
        allow_chain = chain_allowed(src, dst)

        def walk(fmt: str, path: list[Edge], cost: float, seen: set[str]) -> None:
            for edge in graph.get(fmt, ()):
                c = self._edge_cost(edge, engine)
                if c is None:
                    continue
                total = cost + c
                if edge.dst == dst:
                    found.append((total, len(path) + 1, path + [edge]))
                    continue
                if not allow_chain or len(path) + 1 >= max_steps:
                    continue
                if edge.dst not in HUBS or edge.dst in seen:
                    continue
                walk(edge.dst, path + [edge], total + HUB_PENALTY.get(edge.dst, 0.0), seen | {edge.dst})

        walk(src, [], 0.0, {src})
        found.sort(key=lambda t: (t[0], t[1]))
        routes: list[Route] = []
        signatures: set[tuple] = set()
        for _cost, _n, edges in found:
            sig = tuple((id(e.converter), e.dst) for e in edges)
            if sig in signatures:
                continue
            signatures.add(sig)
            routes.append(Route(edges))
            if len(routes) >= limit:
                break
        return routes

    def outputs_for(self, src: str, engine: str = "auto") -> list[str]:
        key = (src, engine)
        cached = self._outputs_cache.get(key)
        if cached is not None:
            return list(cached)
        graph = self.graph()
        reachable: set[str] = set()
        frontier = [(src, 0)]
        visited = {src}
        while frontier:
            fmt, depth = frontier.pop()
            for edge in graph.get(fmt, ()):
                if self._edge_cost(edge, engine) is None:
                    continue
                if edge.dst == src:
                    continue
                if depth == 0 or chain_allowed(src, edge.dst):
                    reachable.add(edge.dst)
                if edge.dst in HUBS and edge.dst not in visited and depth + 1 < 3:
                    visited.add(edge.dst)
                    frontier.append((edge.dst, depth + 1))
        # Hubs reached only as intermediates are not outputs unless allowed.
        result = sorted(reachable, key=_sort_key)
        self._outputs_cache[key] = result
        return list(result)

    def all_input_formats(self) -> list[str]:
        return sorted(self.graph().keys(), key=_sort_key)


_CAT_ORDER = {k: i for i, k in enumerate(CATEGORIES)}


def _sort_key(fmt: str) -> tuple[int, str]:
    f = FORMATS[fmt]
    return (_CAT_ORDER.get(f.category, 99), f.key)


REGISTRY = Registry()
