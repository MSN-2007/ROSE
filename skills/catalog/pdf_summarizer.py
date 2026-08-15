"""
skills/catalog/pdf_summarizer.py — PDF Document Analyzer & Summarizer Skill

Extracts text and structure from local PDF documents and generates structured outlines and word metrics.
"""

from pathlib import Path
import re

SKILL_META = {
    "name": "pdf_summarizer",
    "description": "Extract text, key sections, and metrics from local PDF documents",
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["pdf", "documents", "summary", "reading", "extract"],
}


def run(pdf_path: str, max_chars: int = 2000) -> str:
    """
    Summarize and inspect a local PDF file.

    Args:
        pdf_path: Path to the PDF file on the local machine
        max_chars: Maximum characters to extract for initial synopsis

    Returns:
        Structured summary with page counts, word count, and extracted sample.
    """
    path = Path(pdf_path.strip('"\''))
    if not path.exists():
        return f"PDF file not found at path: {pdf_path}"

    if path.suffix.lower() != ".pdf":
        return f"File is not a PDF: {path.name}"

    extracted_text = ""
    page_count = 0

    # 1. Try pypdf / pypdf2 / pdfplumber if available
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
        page_count = len(reader.pages)
        for page in reader.pages[:10]:
            t = page.extract_text() or ""
            extracted_text += t + "\n"
    except Exception:
        pass

    # 2. Try fitz (PyMuPDF) if pypdf unavailable
    if not extracted_text:
        try:
            import fitz
            doc = fitz.open(str(path))
            page_count = len(doc)
            for page in doc[:10]:
                extracted_text += page.get_text() + "\n"
        except Exception:
            pass

    # 3. Fallback binary extraction of text streams
    if not extracted_text:
        try:
            raw = path.read_bytes()
            # Simple text chunk regex
            matches = re.findall(rb"\(([\w\s.,;:!?-]{4,})\)", raw)
            if matches:
                extracted_text = " ".join(m.decode("latin-1", errors="ignore") for m in matches[:100])
                page_count = max(1, raw.count(b"/Page\n") or raw.count(b"/Page ") or 1)
        except Exception as e:
            return f"Failed to extract text from PDF: {e}"

    if not extracted_text.strip():
        return f"📄 **PDF Document: {path.name}** ({page_count} pages)\n⚠️ Document contains scanned images or encrypted text streams."

    words = len(extracted_text.split())
    preview = extracted_text[:max_chars].strip()

    return (
        f"📄 **PDF Analysis: {path.name}**\n"
        f"• Total Pages: {page_count}\n"
        f"• Approximate Words: ~{words:,}\n"
        f"• File Size: {path.stat().st_size / 1024:.1f} KB\n\n"
        f"📝 **Content Synopsis:**\n"
        f"{preview}..."
    )
