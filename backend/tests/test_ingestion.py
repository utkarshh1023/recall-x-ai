import io
import socket
import zipfile

import pytest
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select

from app.core import storage
from app.embeddings import store
from app.ingestion import web
from app.ingestion.parsers import parse
from app.ingestion.types import Block, IngestionError
from app.ingestion.validation import clean_name, validate
from app.models import Document, DocumentChunk, Entity, ProcessingJob
from tests.conftest import DOSA, SPRING


def make_pdf(pages: list[str]) -> bytes:
    from reportlab.pdfgen import canvas
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for text in pages:
        for i, line in enumerate(text.split("\n")):
            c.drawString(60, 780 - 16 * i, line)
        c.showPage()
    c.save()
    return out.getvalue()


def make_image(text: str) -> Image.Image:
    image = Image.new("RGB", (1100, 160), "white")
    ImageDraw.Draw(image).text((20, 50), text, fill="black", font=ImageFont.load_default(36))
    return image


def make_docx() -> bytes:
    from docx import Document as Docx
    d = Docx()
    d.add_heading("Design", 1)
    d.add_heading("Storage", 2)
    d.add_paragraph("We store vectors in Qdrant.")
    t = d.add_table(2, 2)
    for cell, text in zip([c for r in t.rows for c in r.cells], ["Service", "Port", "Qdrant", "6333"], strict=True):
        cell.text = text
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def test_pdf_keeps_page_numbers():
    parsed = parse("pdf", make_pdf(["First page talks about budgets.", "Second page talks about gardens."]))
    assert [(b.page, "gardens" in b.text) for b in parsed.blocks] == [(1, False), (2, True)]


def test_scanned_pdf_uses_ocr():
    out = io.BytesIO()
    make_image("Scanned invoice total 4250 rupees").save(out, "PDF", resolution=100)
    parsed = parse("pdf", out.getvalue())
    assert parsed.meta["ocr_pages"] == [1] and "4250" in parsed.text


def test_image_ocr_and_no_gps():
    image, out = make_image("Whiteboard: launch on Monday"), io.BytesIO()
    exif = image.getexif()
    exif[0x010F] = "TestCam"
    exif.get_ifd(0x8825)[1] = "N"
    image.save(out, "JPEG", exif=exif)
    parsed = parse("image", out.getvalue())
    assert "launch on" in parsed.text and parsed.meta["make"] == "TestCam" and "gps" not in str(parsed.meta).lower()


def test_docx_headings_and_tables():
    blocks = parse("docx", make_docx()).blocks
    assert blocks[0] == Block("We store vectors in Qdrant.", "Design > Storage")
    assert blocks[1].text == "Service: Qdrant; Port: 6333."


def test_csv_markdown_and_transcript():
    assert "city: Pune; shops: 42." in parse("csv", b"city,shops\nPune,42\n").text
    md = parse("markdown", b"# Title\nintro\n## Part\n```\n# not a heading\n```\n")
    assert md.title == "Title" and [b.heading for b in md.blocks] == ["Title", "Title > Part"]
    vtt = parse("transcript", b"WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n<v Priya>Hello all\n\n00:01:05.500 --> 00:01:09.000\nNext topic\n")
    assert [(b.start_seconds, b.text) for b in vtt.blocks] == [(1.0, "Priya: Hello all"), (65.5, "Next topic")]


@pytest.mark.parametrize("name,data", [
    ("virus.exe", b"MZ" + b"0" * 50), ("fake.pdf", b"this is not a pdf at all"), ("fake.png", b"\x00" * 100), ("empty.txt", b""),
    ("binary.txt", b"abc\x00def"), ("page.html", b"<script>alert(1)</script>"), ("bad.docx", b"PK\x03\x04garbage"), ("noextension", b"hello there")])
def test_bad_files_are_rejected(name, data):
    with pytest.raises(IngestionError):
        validate(name, data, 1)


def test_zip_bomb_and_size_limit():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z, z.open("word/document.xml", "w", force_zip64=True) as f:
        for _ in range(320):
            f.write(b"0" * 1024 * 1024)
    with pytest.raises(IngestionError, match="unsafe"):
        validate("bomb.docx", out.getvalue(), 10)
    with pytest.raises(IngestionError, match="larger"):
        validate("big.txt", b"a" * (1024 * 1024 + 1), 1)


def test_file_names_cannot_traverse():
    assert clean_name("..\\..\\windows\\system32\\evil.txt") == "evil.txt"
    assert clean_name("../../etc/passwd") == "passwd"
    with pytest.raises(ValueError):
        storage.resolve("../../etc/passwd")


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "fd00::1", "0.0.0.0", "100.64.0.1"])
def test_ssrf_addresses_are_blocked(address, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 80))])
    with pytest.raises(IngestionError, match="public"):
        web.fetch("http://innocent.example/")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/", "http://user:pw@example.com/", "http://example.com:22/"])
def test_odd_urls_are_blocked(url):
    with pytest.raises(IngestionError):
        web.fetch(url)


def test_article_extraction():
    html = b"<html><head><title>On Gardens</title></head><body><nav>Home Login</nav><article><h1>On Gardens</h1>" + b"".join(
        f"<p>Tomatoes need {n} hours of sun and regular water to grow well in pots on a balcony.</p>".encode() for n in range(4, 9)
    ) + b"</article></body></html>"
    parsed = parse("url", html)
    assert "Tomatoes" in parsed.text and "Login" not in parsed.text


def test_pipeline_end_to_end(user, db):
    result = user.upload("notes.pdf", make_pdf([SPRING.replace(". ", ".\n")]))
    d = user.get(f"/api/documents/{result['document']['id']}").json()
    assert d["document"]["status"] == "ready" and d["document"]["language"] == "en" and d["chunks"][0]["page"] == 1
    assert {"Spring Boot", "PostgreSQL", "Kafka"} <= {n["name"] for n in user.get("/api/graph").json()["nodes"]}
    raw = user.get(f"/api/documents/{d['document']['id']}/file")
    assert raw.content.startswith(b"%PDF") and "attachment" in raw.headers["content-disposition"]


def test_exact_duplicates_are_detected_per_user(user, other):
    first = user.upload("a.txt", SPRING.encode())
    again = user.upload("renamed.txt", SPRING.encode())
    assert again["document"]["duplicate"] and again["document"]["id"] == first["document"]["id"]
    assert not other.upload("a.txt", SPRING.encode())["document"]["duplicate"]


def test_one_bad_file_does_not_block_the_rest(user):
    r = user.post("/api/documents/upload", files=[("files", ("ok.txt", b"A perfectly fine note about gardens.")), ("files", ("x.exe", b"MZ000000000000"))])
    assert [bool(x["error"]) for x in r.json()] == [False, True]


def test_broken_document_fails_with_a_reason(user):
    result = user.upload("broken.pdf", b"%PDF-1.7 nothing useful here")
    d = user.get(f"/api/documents/{result['document']['id']}").json()["document"]
    assert d["status"] == "failed" and "corrupted" in d["error"]


def test_unexpected_errors_are_retried(user, db, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr("app.services.documents.parse", boom)
    result = user.upload("retry.txt", b"This will fail for a while.")
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.document_id == result["document"]["id"]))
    assert job.status == "queued" and job.attempts == 1 and "boom" not in job.error


def test_delete_removes_every_trace(user, db):
    document_id = user.note("To delete", SPRING)
    keep = user.note("To keep", DOSA)
    user.ask("What is the Spring Boot architecture of the order service?")
    user.post("/api/agents/research", json={"question": "How are order events published to Kafka?"})
    path = storage.resolve(db.get(Document, document_id).storage_path)
    assert path.exists()
    assert user.delete(f"/api/documents/{document_id}").status_code == 204
    db.expire_all()
    assert not path.exists() and db.get(Document, document_id) is None
    assert not db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document_id)).all()
    assert "Kafka" not in db.scalars(select(Entity.name).where(Entity.user_id == user.id)).all()
    assert user.get("/api/agents/runs").json() == []
    ids, _, _ = store.vectors("chunks", user.id, {"document_id": document_id})
    assert ids == []
    assert user.post("/api/search", json={"query": "Kafka Spring Boot", "mode": "keyword"}).json()["results"] == []
    assert user.get(f"/api/documents/{keep}").status_code == 200
    conversation = user.get("/api/conversations").json()[0]["id"]
    citations = user.get(f"/api/conversations/{conversation}").json()[1]["citations"]
    assert citations and all(c["snippet"] == "" and c["evidence"] == [] for c in citations)


def test_documents_from_an_older_pipeline_are_read_again(user, db):
    from app.services.documents import requeue_outdated
    d = user.note("Old", SPRING)
    row = db.get(Document, d)
    row.meta = {k: v for k, v in row.meta.items() if k != "pipeline"}
    db.commit()
    assert requeue_outdated(db) >= 1
    user.work()
    db.expire_all()
    assert db.get(Document, d).meta["pipeline"] >= 2 and requeue_outdated(db) == 0 and user.get(f"/api/documents/{d}").json()["document"]["status"] == "ready"


def test_reprocess_keeps_user_edits(user):
    d = user.note("Original", SPRING)
    user.patch(f"/api/documents/{d}", json={"title": "Renamed", "category": "Work", "tags": ["Java", "java"]})
    assert user.post(f"/api/documents/{d}/reprocess").status_code == 202
    user.work()
    out = user.get(f"/api/documents/{d}").json()["document"]
    assert (out["title"], out["category"], out["tags"], out["status"]) == ("Renamed", "Work", ["java"], "ready")
