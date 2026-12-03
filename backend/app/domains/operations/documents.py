"""Convert uploaded documents to passive, structured reading text."""

import asyncio
import io
import re
from html.parser import HTMLParser
from pathlib import Path, PurePath

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.domains.message.knowledge import UnsupportedFile, _decode, extract_text_async

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_READING_CHARS = 1_000_000
MATERIALS_DIR = Path(__file__).with_name("materials")
MATERIAL_FILES = {
    "mind-map": "百万Sir闲鱼电商思维导图.html",
    "outline": "思维导图大纲.md",
    "methodology": "闲鱼电商完整实操方法论.md",
    "methodology-current": "闲鱼电商完整实操方法论（现行版）.md",
    "platform-rules": "闲鱼平台规则要点.md",
    "operating-guide": "闲鱼运营执行手册.md",
    "methodology-audit": "闲鱼方法论冲突比对.md",
}
KNOWLEDGE_MATERIAL_IDS = ("platform-rules", "methodology-current")
_convert_slots = asyncio.Semaphore(2)


def _markdown_table(rows: list[list[str]]) -> str:
    width = max((len(row) for row in rows), default=0)
    if not width:
        return ""
    normalized = [(row + [""] * width)[:width] for row in rows]
    normalized.insert(1, ["---"] * width)
    return "\n".join(
        "| " + " | ".join(cell.replace("\n", " ").replace("|", "\\|").strip() for cell in row) + " |"
        for row in normalized
    )


class _ReadableHTML(HTMLParser):
    blocked = {"head", "script", "style", "template", "iframe", "object", "svg", "noscript"}
    headings = {"h1", "h2", "h3", "h4", "h5", "h6"}
    blocks = {"article", "main", "section", "div", "p", "blockquote", "pre", "header", "footer", "br"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignored: list[str] = []
        self.parts: list[str] = []
        self.table: list[list[str]] | None = None
        self.cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self.blocked:
            self.ignored.append(tag)
        if self.ignored:
            return
        if tag == "table" and self.table is None:
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.table.append([])
        elif tag in {"td", "th"} and self.table:
            self.cell = []
        elif self.table is None:
            if tag in self.headings:
                self.parts.append("\n\n" + "#" * int(tag[1]) + " ")
            elif tag == "li":
                self.parts.append("\n- ")
            elif tag in self.blocks:
                self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return
        if tag in {"td", "th"} and self.table and self.cell is not None:
            self.table[-1].append("".join(self.cell))
            self.cell = None
        elif tag == "table" and self.table is not None:
            self.parts.extend(("\n\n", _markdown_table(self.table), "\n\n"))
            self.table = self.cell = None
        elif self.table is None and tag in (self.blocks | self.headings):
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self.ignored:
            return
        text = re.sub(r"\s+", " ", data)
        if self.cell is not None:
            self.cell.append(text)
        elif self.table is None and text.strip():
            self.parts.append(text)


def readable_html(source: str) -> str:
    parser = _ReadableHTML()
    parser.feed(source)
    parser.close()
    return re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()


def _word_to_markdown(data: bytes) -> str:
    parts = []
    for block in Document(io.BytesIO(data)).iter_inner_content():
        if isinstance(block, Paragraph) and block.text.strip():
            style = block.style.name if block.style else ""
            if match := re.fullmatch(r"Heading ([1-6])", style):
                parts.append(f"{'#' * int(match[1])} {block.text.strip()}")
            elif style == "Title":
                parts.append(f"# {block.text.strip()}")
            elif style.startswith("List"):
                parts.append(f"- {block.text.strip()}")
            else:
                parts.append(block.text.strip())
        elif isinstance(block, Table):
            parts.append(_markdown_table([[cell.text for cell in row.cells] for row in block.rows]))
    return "\n\n".join(parts)


async def uploaded_reading_text(filename: str, data: bytes, title: str) -> str:
    extension = PurePath(filename).suffix.lower()
    if extension in {".html", ".htm"}:
        try:
            async with _convert_slots:
                text = await asyncio.wait_for(asyncio.to_thread(lambda: readable_html(_decode(data))), timeout=45)
        except TimeoutError as exc:
            raise UnsupportedFile("HTML 排版超时，请拆分文件后重试") from exc
    else:
        if extension not in {".md", ".txt", ".pdf", ".docx"}:
            raise UnsupportedFile("请上传 Markdown、TXT、Word、文字版 PDF 或 HTML 文件")
        text = await extract_text_async(filename, data)
        if extension == ".docx":
            try:
                async with _convert_slots:
                    text = await asyncio.wait_for(asyncio.to_thread(_word_to_markdown, data), timeout=45)
            except TimeoutError as exc:
                raise UnsupportedFile("Word 排版超时，请拆分文件后重试") from exc
    if not text.strip():
        raise UnsupportedFile("未读取到正文，请检查文件内容")
    prepared = text if re.match(r"^#\s+", text.strip()) else f"# {title}\n\n{text}"
    return prepared[:MAX_READING_CHARS]
