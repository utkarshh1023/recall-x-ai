from dataclasses import dataclass, field


@dataclass
class Block:
    """A span of extracted text plus where it came from. Blocks never mix pages or headings."""
    text: str
    heading: str = ""
    page: int | None = None
    start_seconds: float | None = None


@dataclass
class ParsedDocument:
    blocks: list[Block]
    meta: dict = field(default_factory=dict)
    title: str = ""

    @property
    def text(self) -> str:
        return "\n\n".join(b.text for b in self.blocks)


class IngestionError(Exception):
    """Message is safe to show to the user."""
