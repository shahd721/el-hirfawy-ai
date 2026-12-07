
# El-Hirfawy AI Service

Python AI service for OCR and face similarity comparison.

## Requirements

- Python 3.11
- Tesseract OCR
- Arabic and English Tesseract language data

Install dependencies:

```bash
python -m pip install -r requirements-render.txt
```

## Environment Variables

Create a `.env` file:

```env
AI_API_KEY=YOUR_SECRET
```

For local Windows OCR, configure Tesseract if needed:

```env
TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
```

## Run the API

```bash
uvicorn main:app --reload
```

## API Documentation

Open:

http://127.0.0.1:8000/docs

## Face Matching

Endpoint: `POST /face-match`

Content-Type: `multipart/form-data`

Required fields:
- `id_image`: ID card image
- `selfie_image`: selfie image

Header:
- `X-Api-Key`

The response returns a cosine similarity score.

The score is not a probability and does not by itself confirm identity or detect spoofing.

A validated threshold and a separate liveness detection mechanism are required before production identity decisions.

## OCR

Endpoint: `POST /ocr`

Required field:
- `id_image`: ID card image

Header:
- `X-Api-Key`

The response contains extracted text and a national ID candidate.
Manual verification is required.

## Models

The following ONNX models must exist inside the `models/` directory:

- `face_detection_yunet_2023mar.onnx`
- `face_recognition_sface_2021dec.onnx`
