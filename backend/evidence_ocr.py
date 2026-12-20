import base64
from contextlib import closing
from io import BytesIO
import json
import logging
from pathlib import Path
import subprocess
from threading import BoundedSemaphore, Lock
from time import perf_counter

from PIL import Image, ImageOps
import pypdfium2 as pdfium
from transaction_extract import parse_fields

log = logging.getLogger(__name__)
MAX_PDF_PAGES = 3
PDF_RENDER_LOCK = Lock()
OCR_SLOTS = BoundedSemaphore(2)


def encode_image(image):
    image.thumbnail((2200, 2200))
    with BytesIO() as output:
        image.convert("RGB").save(output, format="PNG")
        return base64.b64encode(output.getvalue()).decode("ascii")


def prepare_images(data, media_type):
    if media_type != "application/pdf":
        with Image.open(BytesIO(data)) as image:
            if image.width * image.height > 20_000_000:
                raise ValueError("Image too large to process")
            return [encode_image(ImageOps.exif_transpose(image))], False
    with PDF_RENDER_LOCK, pdfium.PdfDocument(data) as document:
        first_pages = []
        for index in range(min(len(document), MAX_PDF_PAGES)):
            with closing(document[index]) as page:
                longest_side = max(page.get_size())
                if longest_side < 1:
                    raise ValueError("Invalid PDF page dimensions")
                with closing(page.render(scale=min(3, 2200 / longest_side))) as bitmap:
                    first_pages.append(encode_image(bitmap.to_pil()))
        return first_pages, len(document) > MAX_PDF_PAGES


def scan_evidence(data, media_type):
    if not OCR_SLOTS.acquire(blocking=False):
        return {"status": "busy"}
    started = perf_counter()
    try:
        images, truncated = prepare_images(data, media_type)
        result = subprocess.run(
            ["node", str(Path(__file__).with_name("ocr.mjs"))],
            input=json.dumps(images).encode("ascii"),
            capture_output=True,
            check=True,
            timeout=40,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        texts = json.loads(result.stdout)
        fields = parse_fields("\n".join(texts))
        return {
            "status": "complete",
            "fields": fields,
            "pages_scanned": len(images),
            "truncated": truncated,
            "elapsed_ms": round((perf_counter() - started) * 1000),
        }
    except (OSError, ValueError, Image.DecompressionBombError, pdfium.PdfiumError, subprocess.SubprocessError) as error:
        log.warning("Evidence OCR did not finish (%s)", type(error).__name__)
        return {"status": "unavailable"}
    finally:
        OCR_SLOTS.release()
