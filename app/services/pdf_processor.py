import io
import re
import pymupdf
from PIL import Image, ImageOps

from app.services.storage import UPLOAD_ROOT, upload_bytes

MAX_PAGE_WIDTH = 1500  # Crisp textbook clarity with fast encoding


def _encode_as_webp_bytes(img: Image.Image) -> tuple[bytes, int, int]:
    """Fixes phone rotation, preserves clarity, and encodes fast WebP in memory."""
    img = ImageOps.exif_transpose(img)

    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[-1])
        img = background
    elif img.mode != "RGB":
        img = img.convert("RGB")

    if img.width > MAX_PAGE_WIDTH:
        ratio = MAX_PAGE_WIDTH / img.width
        new_size = (MAX_PAGE_WIDTH, int(img.height * ratio))
        img = img.resize(new_size, Image.Resampling.LANCZOS)

    buffer = io.BytesIO()
    img.save(buffer, format="WEBP", quality=84, method=1)
    return buffer.getvalue(), img.width, img.height


def _extract_clean_page_text(page: pymupdf.Page) -> str | None:
    """Extracts PDF text in natural reading order and rejoins broken line wraps."""
    blocks = page.get_text("blocks", sort=True)
    paragraphs: list[str] = []

    for block in blocks:
        if len(block) < 7 or block[6] != 0:
            continue

        raw = block[4].strip()
        if not raw:
            continue

        cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", raw)
        cleaned = cleaned.replace("\uf0b7", "- ").replace("\u2022", "- ")
        cleaned = re.sub(r"-\s*\n\s*", "", cleaned)
        cleaned = re.sub(r"\s*\n\s*", " ", cleaned)
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()

        if cleaned:
            paragraphs.append(cleaned)

    return "\n\n".join(paragraphs) if paragraphs else None


def process_pdf_bytes(book_id: int, pdf_bytes: bytes) -> list[dict]:
    """Splits a PDF into sharp local WebP pages and extracts clean paragraph text."""
    pages_info: list[dict] = []
    matrix = pymupdf.Matrix(2.0, 2.0)

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        total_pages = doc.page_count
        if total_pages == 0:
            raise ValueError("Uploaded PDF has 0 pages.")

        for idx, page in enumerate(doc, start=1):
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            webp_bytes, width, height = _encode_as_webp_bytes(img)
            del pix, img

            image_key = f"books/{book_id}/page_{idx:03d}.webp"
            upload_bytes(image_key, webp_bytes, "image/webp")

            pages_info.append(
                {
                    "page_number": idx,
                    "image_key": image_key,
                    "width": width,
                    "height": height,
                    "text_content": _extract_clean_page_text(page),
                }
            )

            if idx % 25 == 0 or idx == total_pages:
                print(
                    f"[Book {book_id}] Saved {idx}/{total_pages} pages...",
                    flush=True,
                )

    return pages_info


def process_image_files(book_id: int, raw_images: list[bytes]) -> list[dict]:
    """Converts uploaded images into sharp local WebP book pages."""
    pages_info: list[dict] = []

    for idx, img_bytes in enumerate(raw_images, start=1):
        with Image.open(io.BytesIO(img_bytes)) as img:
            webp_bytes, width, height = _encode_as_webp_bytes(img)

        image_key = f"books/{book_id}/page_{idx:03d}.webp"
        upload_bytes(image_key, webp_bytes, "image/webp")

        pages_info.append(
            {
                "page_number": idx,
                "image_key": image_key,
                "width": width,
                "height": height,
                "text_content": None,
            }
        )

    return pages_info