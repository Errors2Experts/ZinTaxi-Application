"""UPI QR for the Driver payment screen (FR-D-10). Static / offline only - no payment gateway."""
import io
from urllib.parse import quote

import qrcode
import qrcode.image.svg


def upi_uri(upi_id, payee, amount=None):
    uri = f"upi://pay?pa={quote(upi_id)}&pn={quote(payee)}&cu=INR"
    if amount:
        uri += f"&am={amount}"
    return uri


def qr_svg(text):
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode()


def payment_payload(driver, amount=None):
    """Uploaded QR image wins; otherwise a QR is generated from the UPI ID. None if neither exists."""
    out = {"amount": amount, "upi_id": driver.upi_id, "image_url": driver.upi_qr.url if driver.upi_qr else "", "svg": ""}
    if driver.upi_id:
        out["svg"] = qr_svg(upi_uri(driver.upi_id, driver.user.display_name, amount))
    out["available"] = bool(out["image_url"] or out["svg"])
    return out
