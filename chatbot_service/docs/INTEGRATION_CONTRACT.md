# عقد التكامل — AI Service ⇄ Main Backend ⇄ Flutter

**Project:** El Hirfawy (حرفاوي)  
**Service:** Python AI Chatbot Service  
**Version:** 2.0.0

---

## 1. حالة التحقق

| العنصر | الحالة |
|---|---|
| Python AI Service APIs | منفّذة |
| Chat API | منفّذ |
| Conversation Restore API | منفّذ |
| Conversation Status Callback | منفّذ |
| Pricing Estimate API | منفّذ |
| Categories API integration | منفّذ في خدمة Python |
| API Key separation | منفّذ |
| Request lifecycle validation | منفّذ |
| Automated tests | 150 passed في آخر تشغيل |
| Main Backend integration | مطلوب اختبار End-to-End |
| Flutter integration | مطلوب اختبار End-to-End |
| Socket.IO events | مسؤولية Main Backend وFlutter، وتحتاج تأكيدًا |
| Production shared persistence | غير منفّذ؛ التخزين الحالي In-Memory |

**ملاحظة:** نجاح اختبارات Python لا يعني أن تكامل Flutter والـ Main Backend تم اختباره بالكامل.

---

## 2. Architecture

```text
Flutter App
    |
    | Socket.IO
    v
Main Backend
    |
    | HTTP + x-api-key
    v
Python AI Service
    |
    +---- Gemini API
    |
    +---- Backend Categories API
    |
    +---- Local Pricing Catalog
    |
    +---- Conversation Store
```

### مسؤوليات كل جزء

**Flutter**
- عرض واجهة المحادثة.
- إرسال رسائل العميل إلى Main Backend.
- استقبال ردود البوت.
- عرض شاشة مراجعة الطلب عند وصول `request:ready` من Main Backend.
- الحصول على تأكيد العميل قبل إنشاء الطلب.

**Main Backend**
- المصادقة على العميل.
- استخراج `userId` من جلسة العميل الموثّقة.
- التواصل مع Python AI Service باستخدام `x-api-key`.
- تمرير رسائل العميل إلى AI Service.
- إرسال ردود AI إلى Flutter.
- إرسال Socket event باسم `request:ready` عندما تسمح استجابة AI بذلك.
- إنشاء Service Request في قاعدة البيانات بعد تأكيد العميل.
- إبلاغ AI Service بتغير حالة الطلب.

**Python AI Service**
- فهم رسائل العميل باللهجة المصرية.
- استخراج بيانات الخدمة المطلوبة.
- تحديد التصنيف المناسب من Backend Categories.
- جمع البيانات الناقصة.
- إدارة حالة المحادثة.
- تجهيز `requestPayload` بعد اكتمال البيانات المطلوبة.
- توفير تقدير سعر حتمي من Pricing Catalog عند توفر البيانات.
- استقبال تحديثات حالة الطلب من Main Backend.

---

## 3. Authentication

هناك مفتاحان منفصلان للاتصال بخدمة Python:

| Header | الغرض | من يستخدمه؟ |
|---|---|---|
| `x-api-key` | حماية Chat وRestore وPricing APIs | Main Backend |
| `x-backend-callback-key` | حماية تحديث حالة المحادثة | Main Backend |

### Environment variables

```env
GEMINI_API_KEY=...
AI_SERVICE_API_KEY=...
BACKEND_CALLBACK_API_KEY=...
```

**قواعد الأمان:**
- `GEMINI_API_KEY` يظل داخل Python AI Service فقط.
- `AI_SERVICE_API_KEY` لا يُرسل إلى Flutter.
- `BACKEND_CALLBACK_API_KEY` لا يُرسل إلى Flutter.
- Flutter لا يتصل بـ Python AI Service مباشرة باستخدام مفاتيح الخدمة.
- Main Backend هو المسؤول عن المصادقة وتحديد `userId`.
- لا تثق Python AI Service في أي Flutter token يرسله العميل باعتباره هوية موثّقة.

---

## 4. Chat API

**Endpoint**

```http
POST /chat
```

**Authentication**

```http
x-api-key: <AI_SERVICE_API_KEY>
Content-Type: application/json
```

### Request

```json
{
  "message": "الحنفية بتسرب في المطبخ",
  "conversationId": "thread-123",
  "userId": "user-9"
}
```

| Field | Required | Description |
|---|---|---|
| `message` | نعم | رسالة العميل |
| `conversationId` | لا | يُترك فارغًا عند إنشاء محادثة جديدة |
| `userId` | نعم | هوية العميل التي يتحقق منها Main Backend |

`userId` مطلوب حتى في أول رسالة، ويجب أن يمرره Main Backend بعد المصادقة.

### Response structure

```json
{
  "reply": "تمام، محتاج أعرف عنوان المكان بالتحديد.",
  "conversationId": "thread-123",
  "messageId": "message-id",
  "createdAt": "2026-12-10T10:00:00Z",
  "status": "COLLECTING_INFORMATION",
  "serviceData": {
    "serviceName": "إصلاح تسريب حنفية",
    "categoryId": "backend-category-id",
    "categoryName": "Plumbing",
    "address": null,
    "description": "إصلاح تسريب حنفية المطبخ",
    "minPrice": null,
    "maxPrice": null,
    "currency": "EGP"
  },
  "missingFields": [
    "address"
  ],
  "requestReady": false,
  "emitReadyEvent": false,
  "idempotencyKey": null,
  "requestPayload": null,
  "pricing": {
    "status": "NO_PRICING_DATA",
    "confidence": "none",
    "hasEstimate": false,
    "minEgp": null,
    "maxEgp": null,
    "currency": "EGP",
    "isEstimateOnly": true
  },
  "budget": {
    "minEgp": null,
    "maxEgp": null,
    "currency": "EGP",
    "comparison": "no_budget"
  },
  "needsServiceChoice": false,
  "serviceOptions": []
}
```

**مهم:** المثال توضيحي لشكل الاستجابة. القيم الفعلية تعتمد على الرسالة وحالة المحادثة والبيانات المستخرجة.

### Response fields

| Field | Description |
|---|---|
| `reply` | رد البوت الذي يظهر للعميل |
| `conversationId` | معرّف المحادثة |
| `messageId` | معرّف الرسالة |
| `createdAt` | وقت إنشاء الرسالة |
| `status` | الحالة الحالية للمحادثة |
| `serviceData` | بيانات الخدمة التي تم جمعها |
| `missingFields` | البيانات المطلوبة التي لم تُجمع بعد |
| `requestReady` | هل تم تجهيز بيانات الطلب؟ |
| `emitReadyEvent` | هل يجب على Backend إرسال `request:ready` لهذه النسخة؟ |
| `idempotencyKey` | مفتاح تمييز نسخة بيانات الطلب |
| `requestPayload` | بيانات الطلب الجاهزة للمراجعة |
| `pricing` | نتيجة تقدير السعر ومصدرها |
| `budget` | ميزانية العميل ومقارنتها بالتقدير |
| `needsServiceChoice` | هل يحتاج العميل للاختيار بين أكثر من خدمة؟ |
| `serviceOptions` | خيارات الخدمات عند الحاجة للاختيار |

### الفرق بين requestReady و emitReadyEvent

- `requestReady = true`: بيانات الطلب مكتملة وجاهزة للمراجعة.
- `emitReadyEvent = true`: هذه أول مرة تصبح فيها نسخة البيانات الحالية جاهزة، وعلى Main Backend إرسال حدث `request:ready`.
- `emitReadyEvent` قيمة Boolean في HTTP response وليست Socket event ترسله Python Service بنفسها.
- لا ترسل `request:ready` لمجرد أن `requestReady` تساوي true في كل رسالة؛ استخدم `emitReadyEvent`.

### Request payload

عندما يكون الطلب جاهزًا، يحتوي `requestPayload` على:

```json
{
  "serviceName": "إصلاح تسريب حنفية",
  "categoryId": "backend-category-id",
  "title": "إصلاح تسريب حنفية",
  "address": "العباسية",
  "description": "إصلاح تسريب حنفية المطبخ",
  "minPrice": null,
  "maxPrice": null,
  "currency": "EGP"
}
```

كل الأسعار بالجنيه المصري `EGP`، وقد تكون `null` عندما لا تتوفر بيانات سعر موثوقة.

---

## 5. Conversation Restore API

يستخدمها Main Backend لاسترجاع بيانات المحادثة عند الحاجة.

**Endpoint**

```http
GET /conversations/{conversationId}?userId=user-9&limit=50
```

**Authentication**

```http
x-api-key: <AI_SERVICE_API_KEY>
```

### Query parameters

| Parameter | Required | Description |
|---|---|---|
| `userId` | نعم | صاحب المحادثة |
| `limit` | لا | عدد الرسائل المطلوب إرجاعها، من 1 إلى 100، والافتراضي 50 |

### Response

تتضمن الاستجابة:
- `conversationId`
- `status`
- `version`
- `serviceData`
- `missingFields`
- `requestReady`
- `idempotencyKey`
- `requestPayload`
- `pricing`
- `budget`
- `messages`
- `createdAt`
- `updatedAt`

يجب أن يمرر Main Backend `userId` الخاص بالعميل الذي يملك المحادثة. لا يمكن استخدام محادثة مستخدم آخر.

---

## 6. Conversation Status Callback

يستخدم Main Backend هذا الـ endpoint لإبلاغ Python Service بتغير حالة الطلب.

**Endpoint**

```http
POST /conversations/{conversationId}/status
```

**Authentication**

```http
x-backend-callback-key: <BACKEND_CALLBACK_API_KEY>
Content-Type: application/json
```

### Request

```json
{
  "status": "CONFIRMED",
  "userId": "user-9"
}
```

### Allowed statuses

القيم الصحيحة المطابقة لـ `RequestStatus`:

```text
NEW
COLLECTING_INFORMATION
NEEDS_CLARIFICATION
READY_FOR_REVIEW
CONFIRMED
SUBMITTED
CANCELLED
```

**تنبيه:** القيمة الصحيحة هي `COLLECTING_INFORMATION`، وليست `COLLECTING`.

### Allowed transitions

| Current status | Allowed next status |
|---|---|
| `NEW` | `CANCELLED` |
| `COLLECTING_INFORMATION` | `CANCELLED` |
| `NEEDS_CLARIFICATION` | `CANCELLED` |
| `READY_FOR_REVIEW` | `CONFIRMED`, `CANCELLED` |
| `CONFIRMED` | `SUBMITTED`, `CANCELLED` |
| `SUBMITTED` | لا يوجد؛ حالة نهائية |
| `CANCELLED` | لا يوجد؛ حالة نهائية |

### Required business flow

```text
READY_FOR_REVIEW
       |
       | Customer confirms
       v
   CONFIRMED
       |
       | Main Backend creates the real request
       v
   SUBMITTED
```

1. Python Service يصل إلى `READY_FOR_REVIEW` ويجهز `requestPayload`.
2. Main Backend يرسل `request:ready` إلى Flutter عندما تكون `emitReadyEvent = true`.
3. Flutter يعرض شاشة مراجعة الطلب.
4. العميل يؤكد الطلب.
5. Main Backend يرسل تحديث الحالة `CONFIRMED`.
6. Main Backend ينشئ Service Request في قاعدة البيانات.
7. بعد نجاح إنشاء الطلب فقط، يرسل Main Backend تحديث الحالة `SUBMITTED`.

**ممنوع الانتقال مباشرة من `READY_FOR_REVIEW` إلى `SUBMITTED`.**

لا ترسل `SUBMITTED` قبل نجاح إنشاء الطلب الفعلي في قاعدة البيانات.

---

## 7. Pricing Estimate API

**Endpoint**

```http
POST /pricing/estimate
```

**Authentication**

```http
x-api-key: <AI_SERVICE_API_KEY>
Content-Type: application/json
```

تستقبل الخدمة بيانات الخدمة والتصنيف والكمية والتعقيد، ثم تتحقق من التصنيف مقابل Backend Categories وتستخرج التقدير من Pricing Catalog.

### Request fields

| Field | Description |
|---|---|
| `categoryId` | معرّف التصنيف القادم من Backend Categories |
| `serviceKey` | معرّف الخدمة الموجود في Pricing Catalog |
| `quantity` | الكمية المطلوبة |
| `complexity` | مستوى التعقيد عند توفره |

### Pricing response

تتضمن الاستجابة بيانات مثل:

- `status`
- `currency`
- `hasEstimate`
- `minEgp`
- `maxEgp`
- `serviceKey`
- `serviceName`
- `categoryId`
- `categoryKey`
- `unit`
- `quantity`
- `selectedVariant`
- `confidence`
- `inspectionRequired`
- `sourceRef`
- `sourceDateContext`
- `evidenceClass`
- `geographicScope`
- `priceValidity`
- `recordOrigin`
- `priceType`
- `materialsIncluded`
- `sparePartsIncluded`
- `requiredClarifications`
- `scopeNote`
- `missingInputs`
- `assumptions`
- `isEstimateOnly`

### Pricing rules

- جميع الأسعار بالجنيه المصري `EGP`.
- Python Pricing Engine هو المسؤول عن الحساب.
- Gemini لا يحسب الأسعار ولا يخترعها.
- إذا لم تتوفر بيانات مناسبة، تكون نتيجة السعر غير متاحة بدل اختراع قيمة.
- التقدير استرشادي وليس عرض سعر ملزمًا.
- قد تتطلب بعض الخدمات معاينة فنية.
- يجب عدم اعتبار `null` سعرًا يساوي صفرًا.

---

## 8. Categories API

تستخدم Python AI Service بيانات التصنيفات من Main Backend.

```http
GET /internal/ai/categories
```

Header:

```http
x-api-key: <BACKEND_API_KEY>
```

يجب أن يتأكد فريق Main Backend من:
- استمرار استخدام اسم الـ header `x-api-key`.
- شكل الاستجابة الفعلي.
- أن كل تصنيف يحتوي على معرّف ثابت واسم يمكن مطابقته مع Pricing Catalog.

### Current categories

| Category | Backend ID |
|---|---|
| Electrical | `6aef681010d68964c54e4d8c` |
| Painting | `6b12a714684930a6a9eb361a` |
| Plumbing | `6b12a733684930a6a9eb361b` |
| Carpentry | `6b12a749684930a6a9eb361c` |
| Plastering | `6b12a767684930a6a9eb361e` |
| Tiling | `6b12a783684930a6a9eb361f` |
| AC Repair | `6b12a79e684930a6a9eb3620` |
| Appliances | `6b12a7c8684930a6a9eb3621` |
| Cleaning | `6b12a7df684930a6a9eb3622` |
| Gardening | `6b12a7f7684930a6a9eb3623` |

هذه المعرّفات يجب أن تظل مطابقة لبيانات Backend الفعلية، ولا يُنصح بتثبيتها داخل Flutter.

---

## 9. Error handling

تستخدم API استجابات HTTP المناسبة، مع تفاصيل الخطأ داخل `detail`.

الشكل العام:

```json
{
  "detail": {
    "code": "ERROR_CODE",
    "message": "Readable error message"
  }
}
```

الحالات المهمة:

| HTTP status | Code | Meaning |
|---|---|---|
| 401 | `INVALID_API_KEY` | مفتاح API غير صحيح أو غير موجود |
| 403 | `CONVERSATION_FORBIDDEN` | المستخدم لا يملك المحادثة |
| 404 | حسب العملية | المحادثة غير موجودة |
| 409 | `REQUEST_ALREADY_CONFIRMED` أو خطأ انتقال حالة | العملية غير مسموح بها في الحالة الحالية |
| 422 | Validation error | بيانات الطلب غير صحيحة |
| 429 | `RATE_LIMITED` | تجاوز حد الرسائل |
| 503 | `AI_UNAVAILABLE` | خدمة AI غير متاحة |
| 503 | `CATEGORIES_UNAVAILABLE` | تعذر الحصول على التصنيفات |
| 500 | `INTERNAL_ERROR` أو `PRICING_ERROR` | خطأ داخلي |

عند استلام `429` يجب على Main Backend مراعاة `Retry-After` إن وُجد.

---

## 10. Socket.IO responsibility

Socket.IO مسؤولية Main Backend وFlutter، وليس Python AI Service.

### Proposed flow

```text
Flutter
   |
   | message
   v
Main Backend
   |
   | POST /chat
   v
Python AI Service
   |
   | ChatResponse
   v
Main Backend
   |
   | message:new / bot:done
   v
Flutter
```

عند اكتمال الطلب:

```text
Python AI Service
   |
   | emitReadyEvent = true
   v
Main Backend
   |
   | request:ready
   v
Flutter
   |
   | Show confirmation screen
   v
Customer confirms
   |
   v
Main Backend creates request
```

### Socket events

أسماء الأحداث التالية مقترحات للتكامل وليست تأكيدًا بأنها منفّذة بالفعل:

| Event | Direction | Purpose |
|---|---|---|
| `message:send` | Flutter → Backend | إرسال رسالة |
| `message:new` | Backend → Flutter | عرض رسالة جديدة |
| `typing` / `typing:state` | حسب الاتفاق | حالة الكتابة |
| `bot:done` | Backend → Flutter | انتهاء رد البوت |
| `request:ready` | Backend → Flutter | الطلب جاهز للمراجعة |
| `error` | Backend → Flutter | عرض خطأ |

يجب الاتفاق على:
- Socket URL.
- Namespace.
- Socket path.
- Authentication payload.
- Room naming.
- Event names.
- Event payload schemas.
- Reconnection behavior.
- هل الرد كامل أم streaming chunks؟
- آلية ربط `conversationId` و`threadId`.

**لا تعتبر أسماء الأحداث أو الـ payloads المقترحة أعلاه عقدًا نهائيًا قبل اعتمادها من فريق Backend وFlutter.**

---

## 11. Persistence and deployment limitations

التخزين الحالي للمحادثات In-Memory.

هذا يعني:
- البيانات قد تضيع عند إعادة تشغيل Python Service.
- لا تتم مشاركة البيانات بين أكثر من worker.
- لا يعتبر هذا التخزين مناسبًا لتشغيل Production متعدد النسخ.

قبل Production يجب اعتماد حل تخزين مشترك مثل Redis أو Database، أو جعل Main Backend مسؤولًا عن تخزين سجل المحادثات مع تصميم آلية استرجاع واضحة.

---

## 12. Responsibilities checklist

### Python AI Service
- [x] Chat endpoint.
- [x] Conversation restore endpoint.
- [x] Status callback endpoint.
- [x] Pricing estimate endpoint.
- [x] Backend category integration.
- [x] API key separation.
- [x] Request lifecycle model.
- [x] Deterministic pricing.
- [x] Automated tests: 150 passed in latest reported run.
- [ ] Production shared persistence.
- [ ] End-to-End verification with Main Backend and Flutter.

### Main Backend
- [ ] Confirm AI Service base URL.
- [ ] Configure `AI_SERVICE_API_KEY` securely.
- [ ] Configure `BACKEND_CALLBACK_API_KEY` securely.
- [ ] Send authenticated `userId` with each chat request.
- [ ] Send `request:ready` only when `emitReadyEvent == true`.
- [ ] Show the confirmation flow in Flutter.
- [ ] Create the real service request only after customer confirmation.
- [ ] Send `CONFIRMED` after customer confirmation.
- [ ] Send `SUBMITTED` only after successful database creation.
- [ ] Implement idempotent request creation.
- [ ] Confirm Socket.IO URL, namespace, path, events, and payloads.
- [ ] Confirm production persistence strategy.

### Flutter
- [ ] Send messages through Main Backend.
- [ ] Display bot responses.
- [ ] Handle conversation IDs.
- [ ] Handle `request:ready`.
- [ ] Show the confirmation screen.
- [ ] Send the customer's confirmation to Main Backend.
- [ ] Handle errors and reconnect behavior.

---

## 13. Final integration acceptance criteria

يُعتبر التكامل جاهزًا بعد نجاح السيناريوهات التالية End-to-End:

1. العميل يرسل رسالة جديدة.
2. Main Backend يرسلها إلى Python AI Service مع `userId` موثّق.
3. AI Service يرجع ردًا وبيانات المحادثة.
4. Flutter يعرض الرد.
5. AI Service يجمع البيانات الناقصة من العميل.
6. عند اكتمال البيانات، AI Service يرجع `requestReady = true`.
7. عند أول جاهزية للنسخة الحالية، يرجع `emitReadyEvent = true`.
8. Main Backend يرسل `request:ready` إلى Flutter.
9. Flutter يعرض شاشة مراجعة الطلب.
10. العميل يؤكد الطلب.
11. Main Backend يرسل `CONFIRMED`.
12. Main Backend ينشئ الطلب في قاعدة البيانات.
13. بعد نجاح الإنشاء، Main Backend يرسل `SUBMITTED`.
14. استرجاع المحادثة يعرض الحالة والبيانات الصحيحة.
15. إعادة إرسال نفس عملية إنشاء الطلب لا تنشئ طلبات مكررة.

**الخلاصة:** Python AI Service يوفر واجهات المحادثة وتجهيز بيانات الطلب والتسعير وإدارة حالة المحادثة. أما Socket.IO، والمصادقة على العميل، وإنشاء الطلب الفعلي في قاعدة البيانات، فهي مسؤولية Main Backend وFlutter.