
import re
import unicodedata


# ==================================================
# 1. Normalize digits and Arabic text
# ==================================================

def normalize_digits(text):
    if not isinstance(text, str):
        return ""

    translation = {}

    for index in range(10):
        translation[ord(chr(0x0660 + index))] = str(index)
        translation[ord(chr(0x06F0 + index))] = str(index)

    return text.translate(translation)


def clean_text(text):
    if not isinstance(text, str):
        return ""

    text = unicodedata.normalize("NFKC", text)
    text = normalize_digits(text)

    # Remove invisible direction marks
    text = re.sub(r"[\u200e\u200f\u202a-\u202e]", "", text)

    return re.sub(r"\s+", " ", text).strip()


# ==================================================
# 2. Read OCR blocks
# ==================================================

def get_text_blocks(ocr_result):
    blocks = ocr_result.get("text_blocks", [])

    if not isinstance(blocks, list):
        return []

    result = []

    for block in blocks:
        if isinstance(block, str):
            text = block
        elif isinstance(block, dict):
            text = block.get("text", "")
        else:
            continue

        text = clean_text(text)

        if text:
            result.append(text)

    return result


# ==================================================
# 3. Extract possible National ID
# ==================================================

def find_national_id(text_blocks, full_text=""):
    """
    Find a 14-digit candidate.
    This does not verify that the ID is authentic.
    """

    sources = []

    if isinstance(full_text, str) and full_text.strip():
        sources.append(full_text)

    sources.extend(text_blocks)

    # Also check neighboring OCR blocks.
    # This helps when OCR splits the number into pieces.
    for index in range(len(text_blocks)):
        sources.append(" ".join(text_blocks[index:index + 8]))

    for source in sources:
        source = normalize_digits(source)

        # Do not join arbitrary numbers from the entire card.
        # Only accept a continuous 14-digit sequence,
        # allowing spaces and hyphens between digits.
        matches = re.findall(
            r"(?<!\d)\d(?:[\s-]*\d){13}(?!\d)",
            source
        )

        for match in matches:
            digits = re.sub(r"\D", "", match)

            if len(digits) == 14:
                return digits

    return None


# ==================================================
# 4. Extract name
# ==================================================

def extract_name(text_blocks):
    """
    Conservative name detection.
    Returns a candidate only when a name label is found.
    """

    text = " ".join(text_blocks)

    patterns = [
        r"(?:الاسم|اسم صاحب البطاقة)\s*[:：\-]?\s*"
        r"([\u0621-\u064A\s]{5,80})"
    ]

    for pattern in patterns:
        match = re.search(pattern, text)

        if match:
            candidate = match.group(1).strip()

            candidate = re.split(
                r"\b(?:العنوان|محل الإقامة)\b",
                candidate
            )[0].strip()

            if len(candidate.split()) >= 2:
                return candidate

    return None


# ==================================================
# 5. Extract address
# ==================================================


def extract_address(text_blocks):
    """
    Extract address blocks while excluding name blocks.
    """

    address_words = [
        "شارع", "مدينة", "منطقة", "حي",
        "قرية", "مركز", "محافظة", "أبراج",
        "برج", "عقار", "القاهرة", "الجيزة"
    ]

    excluded_words = [
        "الاسم", "اسم صاحب البطاقة",
        "دعاء", "محمد"
    ]

    matching_blocks = []

    for block in text_blocks:
        block = clean_text(block)

        # Skip blocks that contain name labels
        if any(word in block for word in excluded_words):
            continue

        if any(word in block for word in address_words):
            matching_blocks.append(block)

    if matching_blocks:
        return "، ".join(matching_blocks)

    # Try explicit address label as fallback
    text = " ".join(text_blocks)

    match = re.search(
        r"(?:العنوان|محل الإقامة)\s*[:：\-]?\s*(.{5,150})",
        text
    )

    if match:
        return match.group(1).strip()

    return None


# ==================================================
# 6. Main extraction function
# ==================================================

def extract_fields(ocr_result):

    if not isinstance(ocr_result, dict):
        raise ValueError("OCR result must be a dictionary.")

    text_blocks = get_text_blocks(ocr_result)

    full_text = clean_text(
        ocr_result.get("full_text", "")
    )

    review_text = []

    if full_text:
        review_text.append(full_text)

    review_text.extend(text_blocks)

    # Remove duplicates while preserving order
    review_text = list(dict.fromkeys(review_text))

    national_id = find_national_id(
        text_blocks,
        full_text
    )

    name = extract_name(text_blocks)
    address = extract_address(text_blocks)

    statuses = {
        "name": "candidate_found" if name else "needs_field_detection",
        "address": "candidate_found" if address else "needs_field_detection",
        "national_id": "candidate_found" if national_id else "not_detected"
    }

    extracted = {
        "success": True,
        "document_type": "egyptian_national_id",

        "fields": {
            "name": name,
            "address": address,
            "national_id": national_id
        },

        "field_confidence": {
            "name": None,
            "address": None,
            "national_id": None
        },

        "field_extraction_status": statuses,

        "ocr_text_for_review": review_text,

        "review_required": True,

        "message": (
            "Possible identity fields were extracted. "
            "Manual verification is required."
        )
    }

    return extracted


