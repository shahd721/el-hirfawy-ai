

import re


# ==================================================
# 1. Normalize Arabic, Persian, and English digits
# ==================================================


def normalize_digits(text):
    """Convert Arabic and Persian digits into English digits."""

    if not isinstance(text, str):
        return ""

    translation = {}

    # Arabic-Indic digits: ٠١٢٣٤٥٦٧٨٩
    for index in range(10):
        translation[ord(chr(0x0660 + index))] = str(index)

    # Persian digits: ۰۱۲۳۴۵۶۷۸۹
    for index in range(10):
        translation[ord(chr(0x06F0 + index))] = str(index)

    return text.translate(translation)



# ==================================================
# 2. Normalize OCR text blocks
# ==================================================

def get_text_blocks(ocr_result):
    """
    Support both formats:

    ["text 1", "text 2"]

    and:

    [{"text": "text 1"}, {"text": "text 2"}]
    """

    blocks = ocr_result.get("text_blocks", [])

    if not isinstance(blocks, list):
        return []

    normalized_blocks = []

    for block in blocks:

        if isinstance(block, str):
            text = block

        elif isinstance(block, dict):
            text = block.get("text", "")

        else:
            continue

        if isinstance(text, str) and text.strip():
            normalized_blocks.append(text.strip())

    return normalized_blocks


# ==================================================
# 3. Extract a possible Egyptian National ID
# ==================================================

def find_national_id(text_blocks, full_text=""):
    """
    Find a possible 14-digit Egyptian National ID.

    This only identifies a candidate.
    It does NOT verify ownership or authenticity.
    """

    all_text = list(text_blocks)

    if isinstance(full_text, str) and full_text.strip():
        all_text.append(full_text)

    for text in all_text:

        text = normalize_digits(text)

        # Allow spaces or hyphens between digits
        matches = re.findall(
            r"(?<!\d)\d(?:[\s-]*\d){13}(?!\d)",
            text
        )

        for match in matches:

            digits_only = re.sub(r"\D", "", match)

            if len(digits_only) == 14:
                return digits_only

    return None


# ==================================================
# 4. Main extraction function
# ==================================================

def extract_fields(ocr_result):
    """
    Convert OCR output into structured identity fields.

    This function can be imported directly into main.py.
    """

    if not isinstance(ocr_result, dict):
        raise ValueError("OCR result must be a dictionary.")

    text_blocks = get_text_blocks(ocr_result)

    full_text = ocr_result.get("full_text", "")

    if not isinstance(full_text, str):
        full_text = ""

    # Combine available OCR text
    review_text = []

    if full_text.strip():
        review_text.append(full_text.strip())

    review_text.extend(text_blocks)

    # Remove duplicate text while preserving order
    review_text = list(dict.fromkeys(review_text))

    # Find possible National ID
    national_id = find_national_id(
        text_blocks,
        full_text
    )

    # Name and address extraction are not implemented yet.
    # Do not guess these fields from OCR text.

    extracted = {
        "success": True,

        "document_type": "egyptian_national_id",

        "fields": {
            "name": None,
            "address": None,
            "national_id": national_id
        },

        "field_confidence": {
            "name": None,
            "address": None,
            "national_id": None
        },

        "field_extraction_status": {
            "name": "not_implemented",
            "address": "not_implemented",
            "national_id": (
                "candidate_found"
                if national_id
                else "not_detected"
            )
        },

        "ocr_text_for_review": review_text,

        "review_required": True,

        "message": (
            "A possible national ID was detected. "
            "Manual verification is required."
            if national_id
            else
            "National ID was not detected. "
            "Manual review is required."
        )
    }

    return extracted
