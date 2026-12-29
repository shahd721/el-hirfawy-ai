import os
import re
import secrets
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from pytesseract import Output

import fastapi
from dotenv import load_dotenv
from starlette.concurrency import run_in_threadpool

from face_match import compare_faces_detailed
from extract_fields import extract_fields


# =========================================================
# 1. CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
MAX_IMAGE_DIMENSION = 8000
FACE_MATCH_THRESHOLD = 0.40   # chosen from evaluation: 0% false accept, ~20% false reject

ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp"
}

tesseract_cmd = os.getenv("TESSERACT_CMD")

if tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

elif os.name == "nt":
    windows_tesseract = Path(
        r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    )

    if windows_tesseract.exists():
        pytesseract.pytesseract.tesseract_cmd = str(
            windows_tesseract
        )


app = fastapi.FastAPI(
    title="El-Hirfawy AI Service",
    description="OCR and Face Matching API",
    version="1.0.0"
)


# =========================================================
# 2. API KEY AUTHENTICATION
# =========================================================

def verify_api_key(
    x_api_key: str = fastapi.Header(
        ...,
        alias="X-Api-Key"
    )
):
    expected_key = os.getenv("AI_API_KEY")

    if not expected_key:
        raise fastapi.HTTPException(
            status_code=500,
            detail="Server API key is missing."
        )

    if not secrets.compare_digest(
        x_api_key,
        expected_key
    ):
        raise fastapi.HTTPException(
            status_code=401,
            detail="Invalid API key."
        )

    return True


# =========================================================
# 3. IMAGE VALIDATION
# =========================================================

async def read_image_bytes(
    image: fastapi.UploadFile
) -> bytes:

    extension = Path(
        image.filename or ""
    ).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise fastapi.HTTPException(
            status_code=400,
            detail="Upload a JPG, JPEG, PNG, or WEBP image."
        )

    try:
        image_bytes = await image.read(
            MAX_FILE_SIZE + 1
        )
    finally:
        await image.close()

    if not image_bytes:
        raise fastapi.HTTPException(
            status_code=400,
            detail="The uploaded image is empty."
        )

    if len(image_bytes) > MAX_FILE_SIZE:
        raise fastapi.HTTPException(
            status_code=413,
            detail="Image size must not exceed 5 MB."
        )

    return image_bytes


def decode_image(image_bytes: bytes):

    array = np.frombuffer(
        image_bytes,
        dtype=np.uint8
    )

    image = cv2.imdecode(
        array,
        cv2.IMREAD_COLOR
    )

    if image is None:
        raise fastapi.HTTPException(
            status_code=422,
            detail="The uploaded file is not a valid image."
        )

    height, width = image.shape[:2]

    if (
        width > MAX_IMAGE_DIMENSION
        or height > MAX_IMAGE_DIMENSION
        or width * height > MAX_IMAGE_PIXELS
    ):
        raise fastapi.HTTPException(
            status_code=413,
            detail="Image dimensions are too large."
        )

    return image


# =========================================================
# 4. NATIONAL ID DIGIT NORMALIZATION
# =========================================================

def normalize_digits(text: str) -> str:

    arabic_digits = "٠١٢٣٤٥٦٧٨٩"
    persian_digits = "۰۱۲۳۴۵۶۷۸۹"

    translation = {}

    for index, digit in enumerate(arabic_digits):
        translation[ord(digit)] = str(index)

    for index, digit in enumerate(persian_digits):
        translation[ord(digit)] = str(index)

    return text.translate(translation)


def find_national_id_candidate(
    text_blocks: list[str]
):

    normalized_text = normalize_digits(
        " ".join(text_blocks)
    )

    candidates = re.findall(
        r"(?<!\d)\d{14}(?!\d)",
        normalized_text
    )

    if candidates:
        return candidates[0]

    return None


# =========================================================
# 5. OCR PROCESSING
# =========================================================

def process_ocr(image):
    """
    OCR using three preprocessing attempts.
    Processes the complete image without region cropping.
    """

    if image is None or image.size == 0:
        raise ValueError("Invalid or empty image.")

    # Convert to grayscale
    if len(image.shape) == 3:
        gray = cv2.cvtColor(
            image,
            cv2.COLOR_BGR2GRAY
        )
    else:
        gray = image.copy()

    # Resize small images
    height, width = gray.shape[:2]

    if max(height, width) < 1400:
        gray = cv2.resize(
            gray,
            None,
            fx=1.5,
            fy=1.5,
            interpolation=cv2.INTER_CUBIC
        )

    # Enhance contrast
    clahe = cv2.createCLAHE(
        clipLimit=2.0,
        tileGridSize=(8, 8)
    )

    enhanced = clahe.apply(gray)

    # OCR attempts
    attempts = []

    for variant_name, processed_image, psm in [
        ("grayscale", gray, 6),
        ("enhanced", enhanced, 6),
        ("enhanced_sparse", enhanced, 11)
    ]:

        results = pytesseract.image_to_data(
            processed_image,
            lang="ara+eng",
            config=f"--oem 1 --psm {psm}",
            output_type=Output.DICT
        )

        text_blocks = []
        confidence_scores = []

        for index, word in enumerate(results["text"]):

            word = str(word).strip()

            if not word:
                continue

            text_blocks.append(word)

            try:
                confidence = float(
                    results["conf"][index]
                )

                if confidence >= 0:
                    confidence_scores.append(confidence)

            except (ValueError, TypeError):
                pass

        average_confidence = (
            sum(confidence_scores) / len(confidence_scores)
            if confidence_scores
            else 0.0
        )

        attempts.append({
            "variant": variant_name,
            "psm": psm,
            "text_blocks": text_blocks,
            "average_confidence": average_confidence,
            "score": (
                average_confidence
                + min(len(text_blocks), 40) * 0.1
            )
        })

    # Select the best OCR attempt
    best = max(
        attempts,
        key=lambda item: item["score"]
    )

    text_blocks = best["text_blocks"]

    extracted_text = " ".join(
        text_blocks
    )

    average_confidence = round(
        best["average_confidence"],
        2
    )

    # Extract structured fields
    structured_result = extract_fields({
        "full_text": extracted_text,
        "text_blocks": text_blocks
    })

    return {
        "success": True,
        "extracted_text": extracted_text,
        "text_blocks": text_blocks,
        "national_id_candidate": (
            structured_result["fields"]["national_id"]
        ),
        "average_ocr_confidence": average_confidence,
        "ocr_preprocessing": best["variant"],
        "ocr_page_segmentation_mode": best["psm"],
        "structured_extraction": structured_result,
        "review_required": True,
        "message": (
            "OCR completed. Verify the extracted information "
            "against the original document."
        )
    }


# =========================================================
# 6. HOME ENDPOINT
# =========================================================

@app.get("/")
def home():

    return {
        "success": True,
        "service": "El-Hirfawy AI",
        "message": "AI service is running.",
        "endpoints": {
            "health": "/health",
            "ocr": "/ocr",
            "face_match": "/face-match",
            "documentation": "/docs"
        }
    }


# =========================================================
# 7. HEALTH CHECK
# =========================================================

@app.get("/health")
def health():

    return {
        "success": True,
        "status": "running",
        "api_key_configured": bool(
            os.getenv("AI_API_KEY")
        )
    }


# =========================================================
# 8. OCR ENDPOINT - FRONT AND BACK
# =========================================================

@app.post("/ocr")
async def ocr_endpoint(

    id_front_image: fastapi.UploadFile = fastapi.File(...),

    id_back_image: fastapi.UploadFile = fastapi.File(...),

    _authenticated: bool = fastapi.Depends(
        verify_api_key
    )
):

    # Read uploaded images
    front_bytes = await read_image_bytes(
        id_front_image
    )

    back_bytes = await read_image_bytes(
        id_back_image
    )

    # Decode images
    front_decoded = await run_in_threadpool(
        decode_image,
        front_bytes
    )

    back_decoded = await run_in_threadpool(
        decode_image,
        back_bytes
    )

    try:

        # Process front image
        front_result = await run_in_threadpool(
            process_ocr,
            front_decoded
        )

        # Process back image
        back_result = await run_in_threadpool(
            process_ocr,
            back_decoded
        )

        # Combine OCR text
        combined_text_blocks = (
            front_result["text_blocks"]
            + back_result["text_blocks"]
        )

        combined_text = " ".join(
            combined_text_blocks
        )

        # Extract combined fields
        combined_structured = extract_fields({
            "full_text": combined_text,
            "text_blocks": combined_text_blocks
        })

        # Calculate average confidence
        confidence_values = [
            value
            for value in [
                front_result["average_ocr_confidence"],
                back_result["average_ocr_confidence"]
            ]
            if value is not None
        ]

        combined_confidence = None

        if confidence_values:
            combined_confidence = round(
                sum(confidence_values) / len(confidence_values),
                2
            )

        # Return response
        return {
            "success": True,

            "front": front_result,

            "back": back_result,

            "combined": {
                "extracted_text": combined_text,
                "text_blocks": combined_text_blocks,
                "national_id_candidate": (
                    combined_structured["fields"]["national_id"]
                ),
                "average_ocr_confidence": combined_confidence,
                "structured_extraction": combined_structured
            },

            "review_required": True,

            "message": (
                "OCR completed for both front and back sides. "
                "Verify the extracted information against "
                "the original national ID."
            )
        }

    except fastapi.HTTPException:
        raise

    except ValueError as error:
        raise fastapi.HTTPException(
            status_code=422,
            detail=str(error)
        )

    except Exception as error:

        print(f"OCR processing error: {error}")

        raise fastapi.HTTPException(
            status_code=500,
            detail=(
                "OCR processing failed. Check Tesseract "
                "installation, language data, and server logs."
            )
        )


# =========================================================
# 9. FACE MATCHING ENDPOINT
# =========================================================


@app.post("/face-match")
async def face_match_endpoint(
    id_image: fastapi.UploadFile = fastapi.File(...),
    selfie_image: fastapi.UploadFile = fastapi.File(...),
    _authenticated: bool = fastapi.Depends(verify_api_key)
):
    # Read images
    id_bytes = await read_image_bytes(id_image)
    selfie_bytes = await read_image_bytes(selfie_image)

    # Decode images
    id_decoded = await run_in_threadpool(
        decode_image,
        id_bytes
    )

    selfie_decoded = await run_in_threadpool(
        decode_image,
        selfie_bytes
    )

    try:
        # Compare faces
        result = await run_in_threadpool(
            compare_faces_detailed,
            id_decoded,
            selfie_decoded
        )

        score = float(result["similarity_score"])
        quality_warnings = result.get("quality_warnings", [])

         
        # Preliminary face matching decision
        if score >= FACE_MATCH_THRESHOLD:
            decision = "match"
        else:
            decision = "not_match"

        # Reason for the decision (shown in the message)
        similarity_percentage = round(score * 100, 2)
        threshold_percentage = round(FACE_MATCH_THRESHOLD * 100, 2)

        if decision == "match":
            reason = (
                f"Match: the face similarity is {similarity_percentage}%, "
                f"which is above the required {threshold_percentage}%."
            )
        else:
            reason = (
                f"Not a match: the face similarity is {similarity_percentage}%, "
                f"which is below the required {threshold_percentage}%."
            )

        if quality_warnings:
            reason += (
                " Image quality warnings were found, "
                "so clearer photos may give a better result."
            )

        # Admin must review every verification request
        admin_review = "pending"


        return {
            "success": True,
            "decision": decision,
"admin_review": admin_review,
"similarity_score": round(score, 4),
"similarity_percentage": round(score * 100, 2),
"quality_warnings": quality_warnings,


            "id_detection_confidence": round(
                result["id_detection_confidence"], 4
            ),

            "selfie_detection_confidence": round(
                result["selfie_detection_confidence"], 4
            ),

            "id_detection_scale": result["id_detection_scale"],

            "selfie_detection_scale": result["selfie_detection_scale"],

            "id_quality": result["id_quality"],

            "selfie_quality": result["selfie_quality"],

           

            "status": "comparison_completed",

            "message": (
                f"{reason} Admin review is required "
                "before approving or rejecting identity verification."
            )
        }

    except fastapi.HTTPException:
        raise

    except ValueError as error:
        raise fastapi.HTTPException(
            status_code=422,
            detail=str(error)
        )

    except cv2.error:
        raise fastapi.HTTPException(
            status_code=422,
            detail="Could not process one or both images."
        )

    except FileNotFoundError:
        raise fastapi.HTTPException(
            status_code=500,
            detail="Face recognition model files are missing."
        )

    except Exception as error:
        print(f"Face matching error: {error}")

        raise fastapi.HTTPException(
            status_code=500,
            detail=(
                "Face matching failed. Check the model files "
                "and server logs."
            )
        )