"""Rebuild datasets/samples from the evaluation corpus, one realistic file format each.

Needs the development requirements (reportlab, python-docx, Pillow).
"""
import json
import textwrap
from pathlib import Path

from docx import Document
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "datasets" / "samples"
corpus = {d["id"]: d for d in map(json.loads, (ROOT / "datasets/eval/corpus.jsonl").read_text(encoding="utf-8").splitlines())}
OUT.mkdir(parents=True, exist_ok=True)


def pdf(doc_id):
    d, styles = corpus[doc_id], getSampleStyleSheet()
    SimpleDocTemplate(str(OUT / f"{doc_id}.pdf"), title=d["title"], author="RecallX samples", invariant=1).build(
        [Paragraph(d["title"], styles["Title"]), Spacer(1, 12), Paragraph(d["text"], styles["BodyText"])])


def docx(doc_id):
    d, out = corpus[doc_id], Document()
    out.core_properties.title = d["title"]
    out.add_heading(d["title"], 1)
    out.add_paragraph(d["text"])
    out.save(OUT / f"{doc_id}.docx")


def image(doc_id):
    d = corpus[doc_id]
    lines = [d["title"], "", *textwrap.wrap(d["text"], 62)]
    picture = Image.new("RGB", (1240, 90 + 46 * len(lines)), "#fbfaf5")
    for i, line in enumerate(lines):
        ImageDraw.Draw(picture).text((60, 45 + 46 * i), line, fill="#1b2233", font=ImageFont.load_default(34))
    picture.save(OUT / f"{doc_id}.png")


def transcript(doc_id):
    cues, speakers = ["WEBVTT", ""], ["Priya", "Rahul", "Neha"]
    for i, sentence in enumerate(corpus[doc_id]["text"].split(". ")):
        cues += [f"00:{i // 6:02}:{i * 10 % 60:02}.000 --> 00:{i // 6:02}:{i * 10 % 60 + 9:02}.000", f"<v {speakers[i % 3]}>{sentence.rstrip('.')}.", ""]
    (OUT / f"{doc_id}-meeting.vtt").write_text("\n".join(cues), encoding="utf-8")


def markdown(doc_id):
    d = corpus[doc_id]
    (OUT / f"{doc_id}.md").write_text(f"# {d['title']}\n\n{d['text']}\n", encoding="utf-8")


special = {"spring-arch": pdf, "lora-notes": pdf, "backup": pdf, "pricing-v1": docx, "pricing-v2": docx, "market": docx, "japan": image, "standup": transcript}
for doc_id in corpus:
    special.get(doc_id, markdown)(doc_id)
(OUT / "aws-costs.csv").write_text("month,service,cost_usd\nAugust,EC2,151\nAugust,RDS,88\nAugust,Transfer,48\nSeptember,EC2,190\nSeptember,RDS,121\nSeptember,Transfer,64\n")
print(len(list(OUT.iterdir())), "files in", OUT)
