"""Local rendering of invitation credentials as printable QR images."""
import base64
import io

import qrcode
from qrcode.image.pure import PyPNGImage


def invitation_qr_data_uri(code: str) -> str:
    """Encode only the login code as an in-memory PNG, with no external service."""
    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=4,
    )
    qr.add_data(code)
    qr.make(fit=True)
    buffer = io.BytesIO()
    qr.make_image(image_factory=PyPNGImage).save(buffer)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
