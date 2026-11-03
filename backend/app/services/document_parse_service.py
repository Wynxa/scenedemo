"""PDF/TXT/DOCX clause extraction (pure-Python, no OCR dependency).

Uses PyPDF2/pypdf for text-layer PDFs; falls back to plain-text reading.
Qwen OCR for scanned pages is optional and handled by qwen_adapter.
"""

from pathlib import Path


def extract_text(path) -> list[dict]:
    """Return list of pages: [{page_no, text, has_text_layer}]."""
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        return _extract_pdf(path)
    if suffix in (".txt", ".md"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        return [{"page_no": 1, "text": text, "has_text_layer": True}]
    if suffix == ".docx":
        return _extract_docx(path)
    raise ValueError(f"不支持的文件类型: {suffix}")


def _extract_pdf(path) -> list[dict]:
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            raise RuntimeError("需要安装 pypdf 以解析 PDF（pip install pypdf）")
    reader = PdfReader(str(path))
    pages = []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        pages.append({
            "page_no": index,
            "text": text.strip(),
            "has_text_layer": bool(text.strip()),
        })
    return pages


def render_pdf_page_image(path, page_no: int, dpi: int = 150) -> bytes:
    """Render one PDF page (1-based) to JPEG bytes via PyMuPDF (no poppler)."""
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        if page_no < 1 or page_no > doc.page_count:
            raise ValueError(f"页码越界: {page_no}/{doc.page_count}")
        zoom = dpi / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)
        pix = doc[page_no - 1].get_pixmap(matrix=matrix, alpha=False)
        return pix.tobytes("jpeg", jpg_quality=85)


def _extract_docx(path) -> list[dict]:
    import zipfile
    from xml.etree import ElementTree as ET

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml")
    root = ET.fromstring(xml)
    paragraphs = [
        "".join(node.text or "" for node in p.iter("{%s}t" % ns["w"]))
        for p in root.iter("{%s}p" % ns["w"])
    ]
    text = "\n".join(p for p in paragraphs if p.strip())
    return [{"page_no": 1, "text": text}]


_CLAUSE_SPLIT_PATTERN = None


def split_clauses(text: str) -> list[dict]:
    """Split a page of regulation text into numbered clauses."""
    import re

    global _CLAUSE_SPLIT_PATTERN
    if _CLAUSE_SPLIT_PATTERN is None:
        _CLAUSE_SPLIT_PATTERN = re.compile(
            r"(?m)^\s*(\d+\.\d+(?:\.\d+)?)[、.．\s]", re.MULTILINE
        )

    matches = list(_CLAUSE_SPLIT_PATTERN.finditer(text))
    if not matches:
        stripped = text.strip()
        return [{"clause_path": "", "text": stripped}] if stripped else []

    clauses = []
    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if body:
            clauses.append({
                "clause_path": match.group(1),
                "text": body,
            })
    return clauses
