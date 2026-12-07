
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

# Protect shared OpenCV model instances.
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

    # Accept an already decoded OpenCV image.
    if isinstance(image_source, np.ndarray):

        image = image_source

        if image.size == 0:
            raise ValueError("Image is empty.")

        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError(
                "Image must be a 3-channel BGR image."
            )

        return image

    # Backward compatibility: accept image paths too.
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

                # Convert bounding box to original-image coordinates.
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
                    "original_box": original_box
                })

    if not candidates:
        raise ValueError(
            "No face detected. Try a clearer, front-facing image."
        )

    # Remove duplicate detections of the same face
    # across different image scales.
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

    # Fail safely if more than one distinct face is detected.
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

def assess_face_quality(image, face, scale):

    x, y, width, height = face[:4]

    x = int(x)
    y = int(y)
    width = int(width)
    height = int(height)

    original_width = float(width / scale)
    original_height = float(height / scale)

    margin_x = int(width * 0.10)
    margin_y = int(height * 0.10)

    x1 = max(0, x - margin_x)
    y1 = max(0, y - margin_y)

    x2 = min(
        image.shape[1],
        x + width + margin_x
    )

    y2 = min(
        image.shape[0],
        y + height + margin_y
    )

    face_crop = image[y1:y2, x1:x2]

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

    if original_width < MIN_FACE_WIDTH:
        warnings.append("Face resolution is low.")

    if original_height < MIN_FACE_HEIGHT:
        warnings.append("Face height is low.")

    if blur_score < 30:
        warnings.append("Face image may be blurry.")

    if brightness < 45:
        warnings.append("Face image may be too dark.")

    elif brightness > 220:
        warnings.append("Face image may be overexposed.")

    return {
        "face_width": round(original_width, 2),
        "face_height": round(original_height, 2),
        "blur_score": round(blur_score, 2),
        "brightness": round(brightness, 2),
        "warnings": warnings
    }


# ==================================================
# 8. EXTRACT FACE FEATURES
# ==================================================

def extract_face_features(detection, recognizer):

    image = detection["image"]
    face = detection["face"]

    aligned_face = recognizer.alignCrop(
        image,
        face
    )

    features = recognizer.feature(
        aligned_face
    )

    if features is None or features.size == 0:
        raise ValueError(
            "Could not extract face features."
        )

    return features


# ==================================================
# 9. COMPARE FACES
# ==================================================

def compare_faces_detailed(id_image_source, selfie_image_source):

    # Serialize access to shared model instances.
    with MODEL_LOCK:

        detector, recognizer = load_models()

        id_detection = detect_face(
            id_image_source,
            detector
        )

        selfie_detection = detect_face(
            selfie_image_source,
            detector
        )

        id_quality = assess_face_quality(
            id_detection["image"],
            id_detection["face"],
            id_detection["scale"]
        )

        selfie_quality = assess_face_quality(
            selfie_detection["image"],
            selfie_detection["face"],
            selfie_detection["scale"]
        )

        id_features = extract_face_features(
            id_detection,
            recognizer
        )

        selfie_features = extract_face_features(
            selfie_detection,
            recognizer
        )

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
        "similarity_score": score,

        "id_detection_confidence": float(
            id_detection["confidence"]
        ),

        "selfie_detection_confidence": float(
            selfie_detection["confidence"]
        ),

        "id_detection_scale": id_detection["scale"],
        "selfie_detection_scale": selfie_detection["scale"],

        "id_quality": id_quality,
        "selfie_quality": selfie_quality,

        "quality_warnings": (
            id_quality["warnings"] +
            selfie_quality["warnings"]
        ),

        "status": "comparison_completed"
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
                round(result["similarity_score"], 4)
            )

            print(
                "ID Detection Confidence:",
                round(result["id_detection_confidence"], 4)
            )

            print(
                "Selfie Detection Confidence:",
                round(result["selfie_detection_confidence"], 4)
            )

            print("ID Quality:", result["id_quality"])
            print("Selfie Quality:", result["selfie_quality"])

            print(
                "Warnings:",
                result["quality_warnings"]
            )

        except (
            ValueError,
            FileNotFoundError,
            cv2.error
        ) as error:

            print("Test failed:", error)
