
from pathlib import Path
from functools import lru_cache
from threading import RLock

import cv2
import numpy as np


# ==================================================
# 1. PROJECT PATHS
# ==================================================

BASE_DIR = Path(__file__).resolve().parent

DETECTOR_PATH = BASE_DIR / "models" / "face_detection_yunet_2023mar.onnx"
RECOGNIZER_PATH = BASE_DIR / "models" / "face_recognition_sface_2021dec.onnx"

ID_IMAGE_PATH = BASE_DIR / "test_images" / "fake_id.png"
SELFIE_IMAGE_PATH = BASE_DIR / "test_images" / "selfie.png"
DIFFERENT_PERSON_PATH = BASE_DIR / "test_images" / "different_person.png"


# ==================================================
# 2. MODEL CONFIGURATION
# ==================================================

DETECTION_THRESHOLD = 0.80
NMS_THRESHOLD = 0.30
TOP_K = 5000

DETECTION_SCALES = (1.0, 1.5, 2.0)

MIN_FACE_WIDTH = 60
MIN_FACE_HEIGHT = 75

MODEL_LOCK = RLock()


# ==================================================
# 3. LOAD MODELS ONCE
# ==================================================

@lru_cache(maxsize=1)
def load_models():

    if not DETECTOR_PATH.exists():
        raise FileNotFoundError(
            f"YuNet model not found: {DETECTOR_PATH}"
        )

    if not RECOGNIZER_PATH.exists():
        raise FileNotFoundError(
            f"SFace model not found: {RECOGNIZER_PATH}"
        )

    detector = cv2.FaceDetectorYN.create(
        str(DETECTOR_PATH),
        "",
        (320, 320),
        DETECTION_THRESHOLD,
        NMS_THRESHOLD,
        TOP_K
    )

    recognizer = cv2.FaceRecognizerSF.create(
        str(RECOGNIZER_PATH),
        ""
    )

    return detector, recognizer


# ==================================================
# 4. READ IMAGE
# ==================================================

def read_image(image_source):

    if isinstance(image_source, np.ndarray):

        image = image_source

        if image.size == 0:
            raise ValueError("Image is empty.")

        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError(
                "Image must be a 3-channel BGR image."
            )

        return image

    image_path = Path(image_source)

    image = cv2.imread(str(image_path))

    if image is None:
        raise ValueError(
            f"Could not read image: {image_path}"
        )

    return image


# ==================================================
# 5. BOX OVERLAP
# ==================================================

def calculate_iou(box_a, box_b):

    ax, ay, aw, ah = box_a
    bx, by, bw, bh = box_b

    x1 = max(ax, bx)
    y1 = max(ay, by)

    x2 = min(ax + aw, bx + bw)
    y2 = min(ay + ah, by + bh)

    intersection_width = max(0.0, x2 - x1)
    intersection_height = max(0.0, y2 - y1)

    intersection = (
        intersection_width * intersection_height
    )

    area_a = aw * ah
    area_b = bw * bh

    union = area_a + area_b - intersection

    if union <= 0:
        return 0.0

    return intersection / union


# ==================================================
# 6. FACE DETECTION AT MULTIPLE SCALES
# ==================================================

def detect_face(image_source, detector):

    original_image = read_image(image_source)

    original_height, original_width = original_image.shape[:2]

    candidates = []

    with MODEL_LOCK:

        for scale in DETECTION_SCALES:

            if scale == 1.0:
                processed_image = original_image.copy()

            else:
                processed_image = cv2.resize(
                    original_image,
                    None,
                    fx=scale,
                    fy=scale,
                    interpolation=cv2.INTER_CUBIC
                )

            height, width = processed_image.shape[:2]

            detector.setInputSize((width, height))

            _, faces = detector.detect(processed_image)

            if faces is None or len(faces) == 0:
                continue

            for face in faces:

                confidence = float(face[-1])

                x, y, w, h = face[:4]

                original_box = (
                    float(x / scale),
                    float(y / scale),
                    float(w / scale),
                    float(h / scale)
                )

                candidates.append({
                    "image": processed_image,
                    "face": face.copy(),
                    "scale": scale,
                    "confidence": confidence,
                    "original_box": original_box,
                    "original_image": original_image
                })

    if not candidates:
        raise ValueError(
            "No face detected. Try a clearer, front-facing image."
        )

    # Remove duplicate detections across scales.
    unique_faces = []

    for candidate in sorted(
        candidates,
        key=lambda item: item["confidence"],
        reverse=True
    ):

        duplicate = False

        for existing in unique_faces:

            overlap = calculate_iou(
                candidate["original_box"],
                existing["original_box"]
            )

            if overlap >= 0.35:
                duplicate = True
                break

        if not duplicate:
            unique_faces.append(candidate)

    if len(unique_faces) > 1:
        raise ValueError(
            "Multiple faces detected. Upload an image containing "
            "only the intended person's face."
        )

    best_result = unique_faces[0]

    best_result["original_size"] = (
        original_width,
        original_height
    )

    return best_result


# ==================================================
# 7. FACE QUALITY CHECKS
# ==================================================

def assess_face_quality(original_image, original_box):

    x, y, width, height = original_box

    x1 = max(0, int(np.floor(x)))
    y1 = max(0, int(np.floor(y)))

    x2 = min(
        original_image.shape[1],
        int(np.ceil(x + width))
    )

    y2 = min(
        original_image.shape[0],
        int(np.ceil(y + height))
    )

    face_crop = original_image[y1:y2, x1:x2]

    if face_crop.size == 0:
        raise ValueError("Invalid face crop.")

    gray_face = cv2.cvtColor(
        face_crop,
        cv2.COLOR_BGR2GRAY
    )

    blur_score = float(
        cv2.Laplacian(
            gray_face,
            cv2.CV_64F
        ).var()
    )

    brightness = float(np.mean(gray_face))

    warnings = []

    if width < MIN_FACE_WIDTH:
        warnings.append("Face resolution is low.")

    if height < MIN_FACE_HEIGHT:
        warnings.append("Face height is low.")

    if blur_score < 30:
        warnings.append("Face image may be blurry.")

    if brightness < 45:
        warnings.append("Face image may be too dark.")

    elif brightness > 220:
        warnings.append("Face image may be overexposed.")

    return {
        "face_width": round(float(width), 2),
        "face_height": round(float(height), 2),
        "blur_score": round(blur_score, 2),
        "brightness": round(brightness, 2),
        "warnings": warnings
    }


# ==================================================
# 8. EXTRACT FACE FEATURES
# ==================================================

def extract_face_features(detection, recognizer):

    aligned_face = recognizer.alignCrop(
        detection["image"],
        detection["face"]
    )

    if aligned_face is None or aligned_face.size == 0:
        raise ValueError(
            "Could not align the detected face."
        )

    features = recognizer.feature(aligned_face)

    if features is None or features.size == 0:
        raise ValueError(
            "Could not extract face features."
        )

    if not np.all(np.isfinite(features)):
        raise ValueError(
            "Invalid face features detected."
        )

    return features


# ==================================================
# 9. COMPARE FACES
# ==================================================

def compare_faces_detailed(id_image_source, selfie_image_source):

    with MODEL_LOCK:

        detector, recognizer = load_models()

        # Detect faces.
        id_detection = detect_face(
            id_image_source,
            detector
        )

        selfie_detection = detect_face(
            selfie_image_source,
            detector
        )

        # Assess quality using original images.
        id_quality = assess_face_quality(
            id_detection["original_image"],
            id_detection["original_box"]
        )

        selfie_quality = assess_face_quality(
            selfie_detection["original_image"],
            selfie_detection["original_box"]
        )

        # Extract aligned face features.
        id_features = extract_face_features(
            id_detection,
            recognizer
        )

        selfie_features = extract_face_features(
            selfie_detection,
            recognizer
        )

        # Calculate cosine similarity.
        score = recognizer.match(
            id_features,
            selfie_features,
            cv2.FaceRecognizerSF_FR_COSINE
        )

        score = float(score)

        if not np.isfinite(score):
            raise ValueError(
                "Face comparison produced an invalid score."
            )

    return {
        "success": True,

        "similarity_score": round(score, 4),

        "decision": "not_calibrated",

        "id_detection_confidence": round(
            float(id_detection["confidence"]), 4
        ),

        "selfie_detection_confidence": round(
            float(selfie_detection["confidence"]), 4
        ),

        "id_detection_scale": id_detection["scale"],

        "selfie_detection_scale": selfie_detection["scale"],

        "id_quality": id_quality,

        "selfie_quality": selfie_quality,

        "quality_warnings": (
            id_quality["warnings"] +
            selfie_quality["warnings"]
        ),

        "status": "comparison_completed",

        "message": (
            "Similarity calculated. A validated threshold "
            "is required before making an identity decision."
        )
    }


# ==================================================
# 10. BACKWARD-COMPATIBLE FUNCTION
# ==================================================

def compare_faces(id_image_path, selfie_image_path):

    result = compare_faces_detailed(
        id_image_path,
        selfie_image_path
    )

    return result["similarity_score"]


# ==================================================
# 11. RUN TESTS
# ==================================================

if __name__ == "__main__":

    tests = [
        ("Card vs matching selfie", SELFIE_IMAGE_PATH),
        ("Card vs different person", DIFFERENT_PERSON_PATH)
    ]

    for label, selfie_path in tests:

        print(f"\n{'=' * 50}")
        print(label)
        print("=" * 50)

        try:

            result = compare_faces_detailed(
                ID_IMAGE_PATH,
                selfie_path
            )

            print(
                "Cosine Similarity:",
                result["similarity_score"]
            )

            print(
                "Decision:",
                result["decision"]
            )

            print(
                "ID Detection Confidence:",
                result["id_detection_confidence"]
            )

            print(
                "Selfie Detection Confidence:",
                result["selfie_detection_confidence"]
            )

            print("ID Quality:", result["id_quality"])

            print("Selfie Quality:", result["selfie_quality"])

            print(
                "Warnings:",
                result["quality_warnings"]
            )

            print("Status:", result["status"])

        except (
            ValueError,
            FileNotFoundError,
            cv2.error
        ) as error:

            print("Test failed:", error)

