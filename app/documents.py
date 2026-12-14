"""Reading uploads, checking drafts, and producing Word and PDF files."""
import io, re, zipfile
from docx import Document
from docx.shared import Pt, Inches
from fpdf import FPDF
from pypdf import PdfReader

STOCK = ["passionate", "leverag", "spearhead", "delve", "synerg", "dynamic", "seamless", "robust",
         "cutting-edge", "fast-paced", "proven track record", "results-driven", "thrilled",
         "i am writing to express", "aligns with", "—"]


def extract(name: str, data: bytes) -> str:
    ext = name.rsplit(".", 1)[-1].lower()
    if ext == "pdf":
        pages = PdfReader(io.BytesIO(data)).pages
        if len(pages) > 30:
            raise ValueError("PDF has more than 30 pages")
        return "\n".join(p.extract_text() or "" for p in pages)
    if ext == "docx":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 30_000_000:
                raise ValueError("file expands too much")
        d = Document(io.BytesIO(data))
        rows = [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows]
        return "\n".join([p.text for p in d.paragraphs] + rows)
    if ext in ("txt", "md"):
        return data.decode("utf-8", errors="replace")
    raise ValueError("only PDF, Word (.docx), .txt and .md files")


def parse(text: str, resume: bool):
    top, first = resume, True
    for line in text.split("\n"):
        line = line.rstrip()
        s = line.strip()
        if not s:
            top = False
            yield "gap", ""
        elif resume and first:
            first = False
            yield "name", s
        elif top:
            yield "contact", s
        elif resume and re.fullmatch(r"[A-Z][A-Z &/,]{2,40}", s):
            yield "head", s
        elif re.match(r"\s*[-•*] ", line):
            yield "bullet", re.sub(r"^\s*[-•*] ", "", line)
        else:
            yield ("entry" if resume and " | " in line else "text"), line


def latin(s: str) -> str:
    for a, b in {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
                 "—": "-", "•": "-", "→": "->", "\t": " "}.items():
        s = s.replace(a, b)
    return s.encode("cp1252", "replace").decode("cp1252")


def pdf(text: str, resume: bool):
    """Return (bytes, page count)."""
    f = FPDF(format="letter", unit="pt")
    f.core_fonts_encoding = "cp1252"
    margin = 43 if resume else 64
    f.set_margins(margin, margin)
    f.set_auto_page_break(True, margin)
    f.add_page()
    for kind, s in parse(latin(text), resume):
        if kind == "gap":
            f.ln(4 if resume else 10)
            continue
        size = 16 if kind == "name" else 11 if kind == "head" else 10 if resume else 11
        f.set_font("Helvetica", "B" if kind in ("name", "head", "entry") else "", size)
        if kind == "bullet":
            f.set_x(margin)
            f.cell(11, size * 1.22, "-")
        else:
            f.set_x(margin)
        f.multi_cell(0, size * 1.22, s, new_x="LMARGIN", new_y="NEXT", align="L")
        if kind == "head":
            f.line(margin, f.get_y(), f.w - margin, f.get_y())
            f.ln(3)
    return bytes(f.output()), f.page_no()


def docx(text: str, resume: bool) -> bytes:
    d = Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Arial", Pt(10 if resume else 11)
    st.paragraph_format.space_after = Pt(0)
    s = d.sections[0]
    s.page_width, s.page_height = Inches(8.5), Inches(11)
    s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Inches(0.6 if resume else 0.9)
    for kind, line in parse(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text), resume):
        p = d.add_paragraph(style="List Bullet" if kind == "bullet" else None)
        run = p.add_run(line)
        run.bold = kind in ("name", "head", "entry")
        if kind in ("name", "head"):
            run.font.size = Pt(16 if kind == "name" else 11)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def has(text: str, term: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term.lower())}(s|es)?(?![a-z0-9+#])", text.lower()) is not None


def check(resume: str, cover: str, keywords: list, profile: dict) -> dict:
    """Deterministic checks, run again after every edit."""
    if not resume.strip():
        return {}
    pages = pdf(resume, True)[1]
    low = (resume + "\n" + cover).lower()
    return {
        "pages": pages,
        "words": len(resume.split()),
        "keywords": [{"term": k["term"], "used": has(resume, k["term"]), "supported": k.get("supported", False)}
                     for k in keywords],
        "stock": ["long dash" if w == "—" else w for w in STOCK if w in low],
        "long": [l[2:70] for l in resume.split("\n") if l.startswith("- ") and len(l.split()) > 23],
        "contact": [f for f in ("email", "phone") if profile.get(f) and profile[f] not in resume],
        "placeholders": "[You answer" in resume + cover or "[Your" in resume + cover,
    }
