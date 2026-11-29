
import os
import qrcode
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("PUBLIC_BASE_URL")

if not BASE_URL:
    raise ValueError("PUBLIC_BASE_URL is missing in .env")

registration_url = f"{BASE_URL}/register"

qr = qrcode.QRCode(
    version=1,
    error_correction=qrcode.constants.ERROR_CORRECT_H,
    box_size=12,
    border=4
)

qr.add_data(registration_url)
qr.make(fit=True)

image = qr.make_image(
    fill_color="black",
    back_color="white"
)

image.save("parking_qr.png")

print("QR Code Generated Successfully!")
print("Registration URL:", registration_url)
print("Saved as: parking_qr.png")
