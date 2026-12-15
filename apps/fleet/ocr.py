"""OCR helper for driver documents (FR-D-05).

OCR is only an *aid*: the values found here pre-fill the form and the Admin must
confirm every one (clause 6.11). If pytesseract / the Tesseract binary are not
installed the upload still works and the Admin simply types the values.
"""
import re
from datetime import date

DL_PATTERN = re.compile(r"\b([A-Z]{2}[\s-]?\d{2}[\s-]?(?:19|20)?\d{2}[\s-]?\d{7})\b")
DATE_PATTERN = re.compile(r"\b(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4})\b")


def run_ocr(path):
    try:
        import pytesseract
        from PIL import Image

        return pytesseract.image_to_string(Image.open(path))
    except Exception:
        return ""


def extract_fields(text):
    """Return (document_number, expiry_date|None) guessed from OCR text."""
    number = ""
    m = DL_PATTERN.search(text.upper())
    if m:
        number = re.sub(r"[\s-]", "", m.group(1))
    expiry = None
    candidates = []
    for line in text.splitlines():
        if re.search(r"valid|expiry|expire|validity|upto|till|nt", line, re.I):
            candidates += DATE_PATTERN.findall(line)
    if not candidates:
        candidates = DATE_PATTERN.findall(text)
    parsed = []
    for d, mth, y in candidates:
        try:
            parsed.append(date(int(y), int(mth), int(d)))
        except ValueError:
            pass
    if parsed:
        expiry = max(parsed)  # the latest date on a licence is its validity end
    return number, expiry


def process_document(doc):
    """Run OCR on a DriverDocument (images only) and store suggestions."""
    name = doc.file.name.lower()
    if not name.endswith((".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")):
        return
    text = run_ocr(doc.file.path)
    doc.ocr_text = text[:5000]
    number, expiry = extract_fields(text)
    if number and not doc.doc_number:
        doc.doc_number = number
    if expiry and not doc.expiry_date:
        doc.expiry_date = expiry
    doc.save(update_fields=["ocr_text", "doc_number", "expiry_date"])
