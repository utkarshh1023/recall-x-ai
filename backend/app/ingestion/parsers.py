"""One small function per format. Each returns blocks that keep page / heading / timestamp."""
import csv
import io
import re
from functools import lru_cache

from app.core.config import get_settings
from app.ingestion.types import Block, IngestionError, ParsedDocument

MIN_PAGE_CHARS = 25  # below this a PDF page is treated as scanned


def decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# ---------- OCR ----------
@lru_cache
def _ocr_engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def ocr(image) -> tuple[str, float]:
    """Text in reading order and mean confidence."""
    import numpy as np
    rows, _ = _ocr_engine()(np.array(image.convert("RGB"))[:, :, ::-1])
    if not rows:
        return "", 0.0
    lines: list[list] = []
    for box, text, _ in sorted(rows, key=lambda r: min(p[1] for p in r[0])):
        top, height = min(p[1] for p in box), max(p[1] for p in box) - min(p[1] for p in box)
        left = min(p[0] for p in box)
        if lines and abs(lines[-1][0] - top) < height * 0.5:
            lines[-1][1].append((left, text))
        else:
            lines.append([top, [(left, text)]])
    text = "\n".join(" ".join(t for _, t in sorted(parts)) for _, parts in lines)
    return text, sum(float(r[2]) for r in rows) / len(rows)


# ---------- formats ----------
# PDFs carry no headings, only lines. These section names are common enough to recognise when they stand alone.
SECTION = re.compile(
    r"(?:\d+(?:\.\d+)*\.?\s+)?((?:(?:professional|work|technical|personal|academic|key|core|relevant|other)\s+)?(?:summary|profile|objective|about me|"
    r"education|experience|employment|projects?|skills|achievements|awards|certifications?|publications|languages|interests|hobbies|"
    r"references|abstract|introduction|background|related work|methods?|methodology|materials and methods|results|discussion|conclusions?|"
    r"future work|acknowledge?ments|appendix|limitations|overview|scope|requirements|responsibilities|deliverables|timeline|budget|"
    r"terms and conditions|payment terms))\s*:?", re.I)
ICON = re.compile(r"(?m)^[#§ïÐð\uf000-\uf8ff]\s+(?=\S+[:@])|\s+[§ïÐð\uf000-\uf8ff]$")  # icon fonts decode to stray letters


def split_sections(text: str, page: int, heading: str) -> tuple[list[Block], str]:
    """Blocks per section, and the section still open at the end of the page."""
    blocks, lines = [], []
    for line in text.split("\n"):
        if m := SECTION.fullmatch(line.strip()):
            if lines:
                blocks.append(Block("\n".join(lines), heading, page))
            heading, lines = m[1].strip().capitalize() if m[1].isupper() else m[1].strip(), []
        else:
            lines.append(line)
    if "\n".join(lines).strip():
        blocks.append(Block("\n".join(lines), heading, page))
    return blocks, heading


def parse_pdf(data: bytes, progress) -> ParsedDocument:
    import pypdfium2 as pdfium
    from pypdf import PdfReader
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        locked = "password" in str(e).lower()
        raise IngestionError("The PDF is password protected" if locked else "The PDF is corrupted") from None
    total = len(pdf)
    if total > get_settings().max_pdf_pages:
        raise IngestionError(f"The PDF has {total} pages; the limit is {get_settings().max_pdf_pages}")
    blocks, scanned, section = [], [], ""
    for i in range(total):
        page = pdf[i]
        text = page.get_textpage().get_text_bounded().replace("\r\n", "\n").strip()
        if len(text) < MIN_PAGE_CHARS:
            recognised, _ = ocr(page.render(scale=200 / 72).to_pil())
            if len(recognised) > len(text):
                text = recognised
                scanned.append(i + 1)
        if text:
            # Undo hard line wraps but keep paragraph breaks; re-join hyphenated words.
            text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
            text = re.sub(r"(?<![.!?:\n])\n(?=[a-z(])", " ", ICON.sub("", text))
            found, section = split_sections(text, i + 1, section)
            blocks += found
        progress((i + 1) / total)
    meta = {"pages": total, "ocr_pages": scanned}
    title = ""
    try:
        info = PdfReader(io.BytesIO(data)).metadata or {}
        title = str(info.get("/Title") or "").strip()
        meta["author"] = str(info.get("/Author") or "").strip()
    except Exception:  # metadata is optional; a malformed info dict must not fail the import
        pass
    return ParsedDocument(blocks, meta, "" if title.lower() in {"untitled", "anonymous"} else title)


def parse_docx(data: bytes, progress) -> ParsedDocument:
    from docx import Document
    from docx.table import Table
    doc = Document(io.BytesIO(data))
    path: list[str] = []
    blocks: list[Block] = []
    headings = tables = 0
    title = (doc.core_properties.title or "").strip()
    for item in doc.iter_inner_content():
        heading = " > ".join(path)
        if isinstance(item, Table):
            tables += 1
            rows = [[c.text.strip() for c in r.cells] for r in item.rows]
            blocks.append(Block(rows_to_text(rows), heading))
            continue
        text = item.text.strip()
        if not text:
            continue
        style = item.style.name if item.style else ""
        if style == "Title":
            title = title or text
        elif m := re.match(r"Heading (\d)", style):
            headings += 1
            path = path[: int(m[1]) - 1] + [text]
        elif blocks and blocks[-1].heading == heading:
            blocks[-1].text += "\n" + text
        else:
            blocks.append(Block(text, heading))
    return ParsedDocument(blocks, {"headings": headings, "tables": tables,
                                   "author": doc.core_properties.author or ""}, title)


def rows_to_text(rows: list[list[str]]) -> str:
    """'Header: value' per row, so a row still makes sense when retrieved on its own."""
    if not rows:
        return ""
    header, *body = rows
    if not body:
        return "; ".join(header) + "."
    return "\n".join("; ".join(f"{h}: {v}" if h else v for h, v in zip(header, r, strict=False) if v) + "."
                     for r in body)


def parse_csv(data: bytes, progress) -> ParsedDocument:
    text = decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        raise IngestionError("The CSV has no rows")
    header, body = rows[0], rows[1:]
    blocks = [Block(rows_to_text([header] + body[i:i + 20]), f"Rows {i + 1}-{min(i + 20, len(body))}")
              for i in range(0, len(body), 20)] or [Block("; ".join(header))]
    return ParsedDocument(blocks, {"rows": len(body), "columns": header})


def parse_markdown(data: bytes, progress) -> ParsedDocument:
    path: list[str] = []
    blocks: list[Block] = []
    buffer: list[str] = []
    title, fenced = "", False

    def flush():
        if text := "\n".join(buffer).strip():
            blocks.append(Block(text, " > ".join(path)))
        buffer.clear()

    for line in decode(data).splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        m = None if fenced else re.match(r"(#{1,6})\s+(.+?)\s*#*$", line)
        if m:
            flush()
            level = len(m[1])
            title = title or (m[2] if level == 1 else "")
            path = path[: level - 1] + [m[2]]
        else:
            buffer.append(line)
    flush()
    return ParsedDocument(blocks, {}, title)


def parse_text(data: bytes, progress) -> ParsedDocument:
    return ParsedDocument([Block(decode(data).strip())])


STAMP = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->")


def parse_transcript(data: bytes, progress) -> ParsedDocument:
    """SRT / WebVTT: cues are merged into roughly half-minute blocks that keep their start time."""
    blocks: list[Block] = []
    for cue in re.split(r"\r?\n\r?\n", decode(data)):
        if not (m := STAMP.search(cue)):
            continue
        start = int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000
        text = " ".join(line for line in cue[m.end():].splitlines()[1:])
        text = re.sub(r"<v ([^>]+)>", r"\1: ", text)
        text = re.sub(r"<[^>]+>", "", text).strip()
        if not text:
            continue
        if blocks and start - blocks[-1].start_seconds < 30:
            blocks[-1].text += "\n" + text
        else:
            blocks.append(Block(text, start_seconds=start))
    return ParsedDocument(blocks, {"timestamped": True})


def parse_image(data: bytes, progress) -> ParsedDocument:
    from PIL import ExifTags, Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 60_000_000
    try:
        image = Image.open(io.BytesIO(data))
        exif = image.getexif()
        meta = {"width": image.width, "height": image.height, "format": image.format}
        image = ImageOps.exif_transpose(image)
        text, confidence = ocr(image)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning, OSError):
        raise IngestionError("The image is too large or corrupted") from None
    # GPS is deliberately dropped: location is sensitive and nothing in the product needs it.
    for tag, value in exif.items():
        if (name := ExifTags.TAGS.get(tag)) in {"DateTime", "Make", "Model"}:
            meta[name.lower()] = str(value)
    meta["ocr_confidence"] = round(confidence, 3)
    if not text:
        raise IngestionError("No readable text was found in the image")
    return ParsedDocument([Block(text)], meta)


def parse_html(data: bytes, progress) -> ParsedDocument:
    import trafilatura
    html = decode(data)
    text = trafilatura.extract(html, output_format="markdown", include_tables=True, include_images=False)
    if not text or len(text) < 80:
        raise IngestionError("No article text could be extracted from the page")
    parsed = parse_markdown(text.encode(), progress)
    info = trafilatura.extract_metadata(html)
    if info:
        parsed.title = info.title or parsed.title
        parsed.meta = {"author": info.author or "", "published": info.date or "", "site": info.sitename or ""}
    return parsed


def parse_audio(data: bytes, progress) -> ParsedDocument:
    from app.ingestion.audio import transcribe
    segments, meta = transcribe(data, progress)
    blocks: list[Block] = []
    for seg in segments:
        line = f"{seg['speaker']}: {seg['text']}" if seg.get("speaker") else seg["text"]
        if blocks and seg["start"] - blocks[-1].start_seconds < 30:
            blocks[-1].text += "\n" + line
        else:
            blocks.append(Block(line, start_seconds=seg["start"]))
    if not blocks:
        raise IngestionError("No speech was recognised in the recording")
    return ParsedDocument(blocks, meta | {"segments": segments})


PARSERS = {"pdf": parse_pdf, "docx": parse_docx, "csv": parse_csv, "markdown": parse_markdown,
           "text": parse_text, "note": parse_markdown, "transcript": parse_transcript,
           "image": parse_image, "url": parse_html, "audio": parse_audio}


def parse(kind: str, data: bytes, progress=lambda fraction: None) -> ParsedDocument:
    parsed = PARSERS[kind](data, progress)
    parsed.blocks = [b for b in parsed.blocks if b.text.strip()]
    if not parsed.blocks:
        raise IngestionError("No text could be extracted from this file")
    return parsed
