
import cv2
import pytesseract
from pytesseract import Output

# Tesseract location on Windows
pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# Read the ID image
image = cv2.imread("test_images/fake_id.png")

if image is None:
    print("ERROR: Could not load the ID image.")
else:
    # Convert image from BGR to RGB
    image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

    # Extract Arabic and English text
    text = pytesseract.image_to_string(
        image,
        lang="ara+eng",
        config="--psm 6"
    )

    print("========== OCR RESULT ==========")
    print(text)
    print("================================")
