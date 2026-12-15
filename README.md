# El Hirfawy — Unified AI Service

A unified Python AI service for **El Hirfawy**, an Egyptian home-services platform.

The service provides four AI capabilities through a single FastAPI application:

1. **Chatbot** — Understands users' service requests and collects missing information.
2. **Pricing** — Estimates service prices using the approved pricing dataset.
3. **OCR** — Extracts information from the front and back of Egyptian ID cards.
4. **Face Matching** — Compares an ID-card face with a selfie to support identity verification.

> **Project status: Ready for Integration Testing — Not Production-ready.**

---

## 1. Technology Stack

- Python 3.11
- FastAPI and Uvicorn
- Pydantic
- Google Gemini
- HTTPX
- OpenCV
- NumPy
- ONNX face detection and recognition models
- Tesseract OCR

## 2. Project Structure

```text
el-hirfawy-ai/
├── app/
│   ├── api/
│   ├── core/
│   ├── data/
│   ├── llm/
│   └── services/
├── docs/
├── models/
├── scripts/
├── tests/
├── .env.example
├── Dockerfile
├── main.py
├── requirements.txt
└── requirements-render.txt
```

## 3. Requirements

- Python 3.11
- Tesseract OCR with Arabic and English language data
- The required ONNX models inside the `models/` directory
- A valid Gemini API key for real Gemini requests

Required model files:

```text
models/face_detection_yunet_2023mar.onnx
models/face_recognition_sface_2021dec.onnx
```

For Windows, install Tesseract OCR and make sure the Arabic (`ara`) and English (`eng`) language data are available.

## 4. Installation

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

For the Render deployment dependency set:

```powershell
python -m pip install -r requirements-render.txt
```

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Configure the required environment variables in `.env`.

**Never commit `.env` or expose API keys in source code or GitHub.**

## 5. Environment Configuration

The main required secrets are:

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Authenticates requests to Google Gemini |
| `AI_SERVICE_API_KEY` | Authenticates Main Backend requests to this service |
| `BACKEND_CALLBACK_API_KEY` | Authenticates backend status callbacks |

Other important settings:

| Variable | Purpose |
|---|---|
| `BACKEND_BASE_URL` | Main Backend base URL |
| `BACKEND_API_KEY` | Optional key for Python-to-Backend category requests; falls back to `AI_SERVICE_API_KEY` if not configured |
| `GEMINI_MODEL` | Gemini model selection |
| `CONVERSATION_STORE` | Conversation storage backend (`sqlite` or `memory`) |
| `CONVERSATION_DB_PATH` | SQLite database location |
| `PRICING_STALE_AFTER_DAYS` | Dataset age threshold for stale pricing warnings |
| `ENABLE_API_DOCS` | Enables or disables Swagger documentation |
| `TESSERACT_CMD` | Optional local path to the Tesseract executable on Windows |

See `.env.example` for the available configuration options and defaults.

Keep the three required secrets separate. Do not use the Flutter application to store or expose the AI service API key.

## 6. Running the Service

Start the application:

```powershell
uvicorn main:app --reload --port 8000
```

To enable Swagger documentation locally, set:

```env
ENABLE_API_DOCS=true
```

Then restart the application and open:

- API root: `http://127.0.0.1:8000/`
- Health: `http://127.0.0.1:8000/health`
- Readiness: `http://127.0.0.1:8000/health/ready`
- Swagger UI: `http://127.0.0.1:8000/docs`

API documentation is disabled by default unless explicitly enabled.

## 7. API Endpoints

All protected AI-service endpoints require the configured API key through the `X-Api-Key` header, except the backend status callback, which uses its dedicated callback key.

### General

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Service information |
| GET | `/health` | Health check |
| GET | `/health/ready` | Readiness check |

### Chatbot

| Method | Endpoint | Description |
|---|---|---|
| POST | `/chat/start` | Starts a conversation |
| POST | `/chat` | Sends a message and receives the chatbot response |
| GET | `/conversations` | Lists a user's conversations; requires `userId` |
| GET | `/conversations/{conversation_id}` | Retrieves conversation details; requires `userId` |
| POST | `/conversations/{conversation_id}/status` | Receives backend lifecycle status updates |

The chatbot uses Gemini to understand the user's request and identify missing information. Python validates the extracted service and category against backend data and calculates pricing using the pricing dataset.

The chatbot does **not** allow Gemini to invent or calculate prices.

When the request is complete, the service can return a `READY_FOR_REVIEW` result and a structured request payload for the Main Backend to process.

### Pricing

| Method | Endpoint | Description |
|---|---|---|
| GET | `/pricing/services?categoryId={categoryId}` | Retrieves available services for a backend category |
| POST | `/pricing/estimate` | Generates a manual service price estimate |

Pricing is calculated by Python using the project's pricing catalog.

- Prices are represented in Egyptian Pounds (EGP).
- Service and category compatibility is validated.
- Gemini is not responsible for calculating prices.
- Missing or invalid pricing information can return `NEEDS_INFO`.
- Stale dataset information is reported through the pricing response.

See `docs/PRICING_DATA_GUIDE.md` for dataset details.

### OCR

| Method | Endpoint | Description |
|---|---|---|
| POST | `/ocr` | Extracts information from an Egyptian ID card |

Content type: `multipart/form-data`

Required fields:

- `id_front_image`
- `id_back_image`

OCR uses Arabic and English Tesseract language data. Extracted information must be reviewed before being treated as verified identity data.

### Face Matching

| Method | Endpoint | Description |
|---|---|---|
| POST | `/face-match` | Compares a face in an ID image with a selfie |

Content type: `multipart/form-data`

Required fields:

- `id_image`
- `selfie_image`

The response includes a similarity score and a decision/review result.

The similarity score is **not a probability**. Face similarity alone does not prove identity and does not provide liveness or anti-spoofing detection. Production identity decisions require validated thresholds, appropriate review procedures, and a separate liveness mechanism.

## 8. Integration Architecture

The intended architecture is:

```text
Flutter Application
        |
        v
Main Backend
(Authentication, authorization,
requests, categories, Socket.IO)
        |
        v
Python AI Service
(Chatbot, Pricing, OCR, Face Matching)
```

Flutter should communicate with the Main Backend. The Main Backend authenticates users and securely forwards authorized requests to the Python AI service.

The AI service must not trust a Flutter-supplied user identity without backend validation.

### Chatbot Request Flow

1. Flutter sends the user's message through the Main Backend.
2. Main Backend forwards the authenticated user and conversation information to the AI service.
3. Python uses Gemini to understand the request and identify missing details.
4. Python validates the service and category against backend data.
5. Python calculates the estimate from the pricing dataset.
6. When the request is ready, Python returns a structured result for backend review.
7. Main Backend handles the confirmation and creates the actual service request.
8. Main Backend sends the appropriate lifecycle status callback to the AI service.

The Main Backend and Flutter teams are responsible for implementing and testing the actual Socket.IO event delivery and request-creation flow.

See `docs/INTEGRATION_CONTRACT.md` for the integration details.

## 9. Conversation Storage

SQLite is the default conversation storage option.

For deployments using SQLite:

- The application needs a writable database directory.
- The database must be stored on a persistent disk to survive restarts and redeployments.
- SQLite deployment should use a single application process.
- Do not rely on an ephemeral filesystem for persistent conversation data.

For multi-worker, horizontally scaled, or serverless deployments, use a shared database or a suitable shared storage solution instead of local SQLite.

## 10. Running Tests

Install the development dependencies and run:

```powershell
python -m pytest -q
```

Check installed package compatibility:

```powershell
python -m pip check
```

Passing local tests does not by itself prove successful integration with the real Gemini API, Main Backend, Flutter application, or production deployment.

## 11. Docker

Build the image:

```bash
docker build -t el-hirfawy-ai .
```

Run the container:

```bash
docker run --env-file .env -p 10000:10000 el-hirfawy-ai
```

The Dockerfile uses Python 3.11 and installs Arabic and English Tesseract language packages.

Docker build and deployment must be tested in an environment where Docker is available.

## 12. Production Readiness Checklist

Before production deployment, the following areas must be completed and verified:

- End-to-end testing with Flutter and Main Backend.
- Verification of real Gemini API behavior and error handling.
- Verification of backend authentication and callback security.
- Confirmation of Socket.IO event delivery and request lifecycle behavior.
- Persistent shared storage for scaled deployments.
- OCR accuracy and ID-field extraction validation.
- Face-matching threshold validation and liveness/anti-spoofing controls.
- Deployment, monitoring, logging, and operational security checks.

---

## Project Status

**Ready for Integration Testing — Not Production-ready.**

This repository contains the unified Python AI service. Flutter and Main Backend integration, production deployment, and end-to-end verification are separate remaining activities.