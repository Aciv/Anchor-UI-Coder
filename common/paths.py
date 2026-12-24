"""One directory contract shared by generation and offline readers."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PagePaths:
    root: Path
    key: str

    def __post_init__(self):
        if not self.key or self.key in (".", "..") or Path(self.key).name != self.key:
            raise ValueError(f"Expected a single page name, got {self.key!r}")

    @property
    def detection(self):
        return self.root / "detections" / f"{self.key}.json"

    @property
    def stages(self):
        return self.root / "stages" / self.key

    @property
    def forest(self):
        return self.stages / "01-forest"

    @property
    def reference(self):
        return self.forest / "reference.png"

    @property
    def layout(self):
        return self.stages / "02-layout"

    @property
    def grounding(self):
        return self.stages / "03-grounding"

    @property
    def plan(self):
        return self.grounding / "model-plan.json"

    @property
    def generation(self):
        return self.stages / "04-generation"

    @property
    def flow(self):
        return self.generation / "flow-view.json"

    @property
    def llm(self):
        return self.stages / "llm"

    @property
    def responses(self):
        return self.llm / "responses"

    @property
    def final(self):
        return self.root / "final" / self.key

    @property
    def html(self):
        return self.final / "index.html"

    @property
    def audit(self):
        return self.root / "audit" / self.key

    @property
    def forest_data(self):
        return self.forest / "visual-forest.json"

    @property
    def semantic(self):
        return self.layout / "semantic-tree.json"

    @property
    def review(self):
        return self.layout / "leaf-review.json"

    @property
    def reviewed(self):
        return self.layout / "reviewed-tree.json"

    @property
    def assets(self):
        return self.generation / "assets.json"

    @property
    def context(self):
        return self.llm / "context.json"

    def prepare(self):
        for folder in (
            self.forest,
            self.layout,
            self.grounding,
            self.generation,
            self.llm,
        ):
            folder.mkdir(parents=True, exist_ok=True)


def link(target, folder):
    """Relative URL for local reports, including page names with spaces."""
    from os.path import relpath
    from urllib.parse import quote

    return quote(Path(relpath(target, folder)).as_posix())
