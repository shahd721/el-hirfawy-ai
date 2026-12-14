from pathlib import Path
from functools import lru_cache
from threading import RLock

import cv2
import numpy as np


# ==================================================
# 1. PROJECT SETTINGS
# ==================================================

BASE_DIR = Path(__file__).resolve().parent

DETECTOR_PATH = BASE_DIR / "models" / "face_detection_yunet_2023mar.onnx"
RECOGNIZER_PATH = BASE_DIR / "models" / "face_recognition_sface_2021dec.onnx"

DETECTION_THRESHOLD = 0.80
NMS_THRESHOLD = 0.30
TOP_K = 5000

MIN_FACE_WIDTH = 60
MIN_FACE_HEIGHT = 75

DETECTION_SCALES = (1.0, 1.5, 2.0)

MODEL_LOCK = RLock()


# ==================================================
# 2. LOAD MODELS
# ==================================================

@lru_cache(maxsize=1)
def load_models():

    if not DETECTOR_PATH.exists():
        raise FileNotFoundError(
            f"Face detector model not found: {DETECTOR_PATH}"
        )

    if not RECOGNIZER_PATH.exists():
        raise FileNotFoundError(
            f"Face recognizer model not found: {RECOGNIZER_PATH}"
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
# 3. IMAGE VALIDATION
# ==================================================

def validate_image(image, image_name="image"):

    if image is None:
        raise ValueError(f"{image_name} is empty or invalid.")

    if not isinstance(image, np.ndarray):
        raise ValueError(f"{image_name} must be a valid image array.")

    if image.size == 0:
        raise ValueError(f"{image_name} is empty.")

    if len(image.shape) != 3 or image.shape[2] != 3:
        raise ValueError(f"{image_name} must be a 3-channel BGR image.")

    return image


# ==================================================
# 4. FACE BOX HELPERS
# ==================================================

def calculate_iou(box1, box2):

    x1, y1, w1, h1 = box1
    x2, y2, w2, h2 = box2

    left = max(x1, x2)
    top = max(y1, y2)
    right = min(x1 + w1, x2 + w2)
    bottom = min(y1 + h1, y2 + h2)

    intersection = max(0, right - left) * max(0, bottom - top)

    area1 = w1 * h1
    area2 = w2 * h2

    union = area1 + area2 - intersection

    if union <= 0:
        return 0.0

    return intersection / union


def remove_duplicate_faces(detections):

    detections.sort(
        key=lambda item: item["confidence"],
        reverse=True
    )

    unique_faces = []

    for detection in detections:

        duplicate = False

        for existing in unique_faces:

            if calculate_iou(
                detection["box"],
                existing["box"]
            ) >= 0.45:

                duplicate = True
                break

        if not duplicate:
            unique_faces.append(detection)

    return unique_faces


# ==================================================
# 5. FACE DETECTION
# ==================================================

def detect_faces(image, detector):

    height, width = image.shape[:2]

    detections = []

    for scale in DETECTION_SCALES:

        if scale == 1.0:
            resized = image
        else:
            resized = cv2.resize(
                image,
                None,
                fx=scale,
                fy=scale,
                interpolation=cv2.INTER_CUBIC
            )

        resized_height, resized_width = resized.shape[:2]

        with MODEL_LOCK:

            detector.setInputSize(
                (resized_width, resized_height)
            )

            _, faces = detector.detect(resized)

        if faces is None:
            continue

        for face in faces:

            x, y, w, h = face[:4]

            confidence = float(face[14])

            if confidence < DETECTION_THRESHOLD:
                continue

            # Convert coordinates to original image size.
            x = int(x / scale)
            y = int(y / scale)
            w = int(w / scale)
            h = int(h / scale)

            # Keep the box inside the image.
            x = max(0, x)
            y = max(0, y)

            w = min(w, width - x)
            h = min(h, height - y)

            if w <= 0 or h <= 0:
                continue

            detections.append({
    "box": (x, y, w, h),
    "confidence": confidence,
    "landmarks": face[4:14] / scale,
    "scale": scale
})

    return remove_duplicate_faces(detections)


# ==================================================
# 6. FACE QUALITY
# ==================================================

def assess_face_quality(image, box):

    x, y, w, h = box

    face_crop = image[y:y + h, x:x + w]

    if face_crop.size == 0:
        raise ValueError("Could not extract the detected face.")

    gray = cv2.cvtColor(
        face_crop,
        cv2.COLOR_BGR2GRAY
    )

    blur_score = float(
        cv2.Laplacian(
            gray,
            cv2.CV_64F
        ).var()
    )

    brightness = float(np.mean(gray))

    warnings = []

    if w < MIN_FACE_WIDTH or h < MIN_FACE_HEIGHT:
        warnings.append("Face resolution is low.")

    if blur_score < 30:
        warnings.append("Face image is blurry.")

    if brightness < 40:
        warnings.append("Face image is too dark.")

    elif brightness > 220:
        warnings.append("Face image is too bright.")

    return {
        "face_width": round(float(w), 2),
        "face_height": round(float(h), 2),
        "blur_score": round(blur_score, 2),
        "brightness": round(brightness, 2),
        "warnings": warnings
    }


# ==================================================
# 7. EXTRACT FACE FEATURES
# ==================================================

def extract_face_features(image, detection, recognizer):

    box = detection["box"]

    face_quality = assess_face_quality(image, box)

    # YuNet detection result: box + 5 facial landmarks.
    x, y, w, h = box

    landmarks = detection["landmarks"]

    face_row = np.concatenate([
        np.array([x, y, w, h], dtype=np.float32),
        np.asarray(landmarks, dtype=np.float32),
        np.array([detection["confidence"]], dtype=np.float32)
    ]).reshape(1, 15)

    with MODEL_LOCK:

        aligned_face = recognizer.alignCrop(
            image,
            face_row
        )

        features = recognizer.feature(
            aligned_face
        )

        # Also read the mirrored face and average both results.
        flipped_features = recognizer.feature(
            cv2.flip(aligned_face, 1)
        )

    if features is None or features.size == 0:
        raise ValueError("Could not extract face features.")

    features = (
        features / np.linalg.norm(features)
        + flipped_features / np.linalg.norm(flipped_features)
    ).astype(np.float32)

    return features, face_quality


# ==================================================
# 8. COMPARE TWO FACES
# ==================================================

def compare_faces_detailed(id_image, selfie_image):

    id_image = validate_image(
        id_image,
        "ID image"
    )

    selfie_image = validate_image(
        selfie_image,
        "Selfie image"
    )

    detector, recognizer = load_models()

    # Detect faces in both images.
    id_faces = detect_faces(
        id_image,
        detector
    )

    selfie_faces = detect_faces(
        selfie_image,
        detector
    )

    if len(id_faces) == 0:
        raise ValueError("No face detected in the ID image.")

    if len(selfie_faces) == 0:
        raise ValueError("No face detected in the selfie image.")

    if len(id_faces) > 1:
        raise ValueError("Multiple faces detected in the ID image.")

    if len(selfie_faces) > 1:
        raise ValueError("Multiple faces detected in the selfie image.")

    # Extract face features.
    id_features, id_quality = extract_face_features(
        id_image,
        id_faces[0],
        recognizer
    )

    selfie_features, selfie_quality = extract_face_features(
        selfie_image,
        selfie_faces[0],
        recognizer
    )

    # Calculate cosine similarity.
    with MODEL_LOCK:

        similarity_score = float(
            recognizer.match(
                id_features,
                selfie_features,
                cv2.FaceRecognizerSF_FR_COSINE
            )
        )

    # Collect quality warnings.
    quality_warnings = []

    for warning in id_quality["warnings"]:
        quality_warnings.append(
            f"ID image: {warning}"
        )

    for warning in selfie_quality["warnings"]:
        quality_warnings.append(
            f"Selfie image: {warning}"
        )

    # Keep the decision uncalibrated here.
    # The decision threshold is handled in main.py.
    return {
    "success": True,

    "similarity_score": round(similarity_score, 4),

    "decision": "not_calibrated",

    "id_detection_confidence": round(
        id_faces[0]["confidence"], 4
    ),

    "selfie_detection_confidence": round(
        selfie_faces[0]["confidence"], 4
    ),

    "id_detection_scale": id_faces[0]["scale"],
    "selfie_detection_scale": selfie_faces[0]["scale"],

    "id_quality": id_quality,
    "selfie_quality": selfie_quality,

    "quality_warnings": quality_warnings,

    "status": "comparison_completed"
}


# ==================================================
# 9. SIMPLE TEST
# ==================================================

if __name__ == "__main__":

    id_path = BASE_DIR / "test_images" / "fake_id.png"
    selfie_path = BASE_DIR / "test_images" / "selfie.png"
    different_path = BASE_DIR / "test_images" / "different_person.png"

    print("\n========== SAME PERSON TEST ==========")

    id_image = cv2.imread(str(id_path))
    selfie_image = cv2.imread(str(selfie_path))

    try:
        result = compare_faces_detailed(
            id_image,
            selfie_image
        )

        print(result)

    except Exception as error:
        print("Error:", error)

    print("\n========== DIFFERENT PERSON TEST ==========")

    different_image = cv2.imread(str(different_path))

    try:
        result = compare_faces_detailed(
            id_image,
            different_image
        )

        print(result)

    except Exception as error:
        print("Error:", error)





