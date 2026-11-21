# Bhoomi RTC (Pahani) Land Record Digitization Portal

Government administrative portal for land record (RTC / Form 16 / Pahani) digitization, built strictly per `docs/MASTER_SPEC.md` and `.agent/rules/rtc-project.md`.

---

## 1. Implemented Features

### Phase 1: Inspection & Planning
- Thorough environment evaluation for Python 3.12, Node.js v24, and PostgreSQL 19.
- Live test of PaddleOCR for English (`PP-OCRv6`) and Kannada (`ka_PP-OCRv3_mobile_rec`).

### Phase 2: Database & Authentication
- **10 PostgreSQL Tables** with foreign keys, indexes, and constraints.
- **Role-Based Access Control**: Strictly two roles: `UPLOADER` and `VERIFIER`.
- **Security**: Argon2/Bcrypt password hashing, JWT authentication with expiration.
- **Audit Logging**: Structured JSON logging for all authentications, uploads, OCR events, and verifications.
- **Employee Provisioning**: Script `import_employees.py` supporting batch CSV import and interactive creation with hidden console input.

### Phase 3: Upload Workflow & Validation
- **Strict File Validation**: Magic-byte MIME detection, file size enforcement, Pillow dimensions/integrity checks, and PyMuPDF PDF structure validation.
- **Secure Storage**: Files saved outside public paths with safe generated filenames (`storage/documents/YYYY/MM/<uuid>.<ext>`), preventing path traversal.
- **Status Machine**: `UPLOADED` $\rightarrow$ `VALIDATING` $\rightarrow$ `OCR_PENDING` (or `REUPLOAD_REQUIRED`).
- **File Streaming**: Role-checked endpoint (`GET /api/v1/documents/{id}/file`) preventing unauthorized or cross-uploader downloads.

### Phase 4: OCR Engine & Field Extraction
- **Image Preprocessing**: OpenCV pipeline with deskew angle correction, bilateral denoising, CLAHE contrast enhancement, resolution scaling, and Laplacian sharpness check.
- **Dual-Model PaddleOCR**: CPU execution with `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=False`, running English (`en`) and Kannada (`ka`) models. Raw outputs, bounding boxes, and token confidences preserved in `ocr_results`.
- **6 Mandatory Field Groups**:
  1. *Survey and Hissa Number*
  2. *Landowner Name(s)* (child table `rtc_landowners`)
  3. *Total Land Extent* (Acres and Guntas)
  4. *Village / Hobli / Taluk*
  5. *Mutation Number* (null if absent)
  6. *Crop Name and Cultivated Area* (child table `rtc_crops`)
- **Dual Confidences**: Arithmetic mean OCR confidence and structural domain validation confidence. Fields $<40\%$ flagged for mandatory review.

### Phase 5: Verifier Interface & Workflow
- **Claim & Concurrency**: Verifier queue with `POST /claim` preventing concurrent editing conflicts (409 Conflict).
- **Side-by-Side Workspace**:
  - *Left*: PyMuPDF page rendering, zoom controls (50%–250%), page navigation, and red bounding-box focus overlay.
  - *Right*: Editable inputs for all 6 groups, dynamic owner/crop additions/removals, and low-confidence alert badges.
- **Strict Verification Gate**: Submission disabled until all 6 groups are reviewed and confirmed. Never approved automatically.
- **Actions**: Save Draft (`UNDER_VERIFICATION`), Submit (`VERIFIED`), and Return for Reprocessing (`OCR_PENDING` with mandatory remarks).

### Phase 6: Dashboards & Analytics
- **Uploader Dashboard**: Live database SQL counts (total, today, this week, this month, successfully processed, currently processing, pending OCR, failed) with own-documents isolation.
- **Verifier Dashboard**: Live metrics (total assigned, pending verification, verified, documents requiring correction, processed today, and average verification time).
- **Filtered History**: Real-time SQL filters by date range, status, uploader code, and document ID.
- **Bilingual Interface**: Kannada and English support via client-side i18n layer without translating extracted document values.

---

## 2. Database Schema (10 Tables)

| Table | Purpose | Key Columns / Indexes |
|---|---|---|
| `employees` | Staff credentials & roles | `employee_id` (UK), `role` (`UPLOADER`/`VERIFIER`), `password_hash`, `status` |
| `documents` | Uploaded land record metadata | `id`, `file_hash`, `storage_path`, `uploaded_by_id`, `assigned_verifier_id`, `processing_status`, `verification_status` |
| `processing_jobs` | DB-backed queue for OCR worker | `id`, `document_id`, `status` (`PENDING`/`PROCESSING`/`COMPLETED`/`FAILED`), `attempts` |
| `ocr_results` | Raw OCR outputs per page | `document_id`, `page_number`, `raw_text`, `bounding_boxes`, `overall_confidence` |
| `rtc_records` | Normalized land record values | `document_id` (UK), `survey_number`, `hissa_number`, `total_acres`, `total_guntas`, `village`, `hobli`, `taluk`, `mutation_number` |
| `rtc_landowners` | Landowner entries (1-to-many) | `rtc_record_id` (FK), `owner_name`, `sequence_no` |
| `rtc_crops` | Crop entries (1-to-many) | `rtc_record_id` (FK), `crop_name`, `cultivated_acres`, `cultivated_guntas` |
| `document_fields` | Field-level extracted values | `document_id`, `field_key`, `extracted_value`, `normalized_value`, `corrected_value`, `ocr_confidence`, `validation_confidence`, `bbox` |
| `verification_history` | Audit trail of edits & approvals | `document_id`, `verifier_id`, `field_key`, `previous_value`, `new_value`, `action`, `remarks` |
| `audit_logs` | System security audit trail | `employee_id`, `action`, `ip_address`, `details` (JSON), `created_at` |

---

## 3. API Endpoints

### Authentication
- `POST /api/v1/auth/login`: Authenticate with Employee ID + password; returns JWT.
- `GET /api/v1/auth/me`: Retrieve current employee session details.

### Documents & Upload (Uploader Only)
- `POST /api/v1/documents/upload`: Upload RTC (JPG/PNG/PDF); creates processing job.
- `GET /api/v1/documents`: Paginated list of uploads (uploaders see own only).
- `GET /api/v1/documents/{id}`: Document metadata.
- `GET /api/v1/documents/{id}/file`: Authenticated streaming file access (role-checked).

### Verification (Verifier Only)
- `GET /api/v1/verification/queue`: Queue of documents pending or under review.
- `POST /api/v1/verification/documents/{id}/claim`: Claim document (prevents editing conflicts).
- `GET /api/v1/verification/documents/{id}`: Full workspace data (fields, owners, crops, history).
- `GET /api/v1/verification/documents/{id}/pages/{page}/image`: Rendered page image.
- `POST /api/v1/verification/documents/{id}/save-draft`: Save in-progress corrections.
- `POST /api/v1/verification/documents/{id}/submit`: Legally approve document (all 6 groups required).
- `POST /api/v1/verification/documents/{id}/return`: Return for reprocessing with mandatory remarks.

### Analytics & Dashboards
- `GET /api/v1/analytics/uploader`: Real SQL counts for uploader dashboard.
- `GET /api/v1/analytics/verifier`: Real SQL metrics for verifier dashboard.
- `GET /api/v1/analytics/verifier/history`: Filtered verification history table.

---

## 4. OCR Integration Details
- **Engine**: PaddleOCR 3.3.1 on CPU using Python 3.12.
- **Hardware Flag**: `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=False` to prevent Windows CPU instruction crashes.
- **PDF Pipeline**: PyMuPDF (`pymupdf`) renders pages individually at 300 DPI.
- **OpenCV Pipeline**: Grayscale conversion, Laplacian readability check ($\ge 30$), bilateral noise filtering, CLAHE contrast enhancement, and minAreaRect skew angle correction.
- **Dual Recognition**: Runs both English (`PP-OCRv6`) and Kannada (`ka_PP-OCRv3_mobile_rec`), merging tokens by reading order.

---

## 5. Known Limitations
1. **Kannada Conjunct Character Accuracy**: PaddleOCR's Kannada mobile model struggles with complex conjunct characters (ವತ್ತಕ್ಷರಗಳು) and cursive fonts, frequently producing OCR confidence scores between 30% and 65%. All low-confidence fields require human verifier review.
2. **Synthetic Testing**: No confidential government paper scans were included in the repository; testing was executed using synthetic documents generated with Microsoft Nirmala UI and PyMuPDF.
3. **Single Process OCR**: PaddleOCR model instances are memory-heavy; the background worker runs as a dedicated singleton process.

---

## 6. Verification Checklist

### Tested (49 Passed Automated Tests)
- [x] **Authentication**: Successful login, wrong password, nonexistent employee, suspended employee, expired JWT, invalid JWT, and role-based endpoint protection.
- [x] **Upload Workflow**: Valid JPG, PNG, and PDF upload; corrupted image rejection; renamed `.exe` magic-byte rejection; oversized file rejection; invalid doc type (`AADHAAR`) rejection.
- [x] **Access Control**: Uploader isolation (cannot download or see another uploader's document); verifier-only endpoints blocked for uploaders; unauthenticated file download blocked (401).
- [x] **OpenCV Preprocessing**: Readability check, resizing, contrast enhancement, and deskew angle calculation.
- [x] **Real PaddleOCR Engine**: Execution of both `en` and `ka` models, generating real raw text, token bounding boxes, and confidences.
- [x] **Field Extraction**: Label-anchored spatial rules on all 6 field groups; missing fields set to null with 0.0 confidence; separate OCR vs validation confidences.
- [x] **Verification Workspace**: Queue retrieval, claim lock conflict (409), draft save and reload, premature submission rejection (400), certified verification approval, return for reprocessing with remarks.
- [x] **Analytics & Dashboards**: SQL counts for uploader metrics, SQL metrics for verifier dashboard, average verification time calculation, empty states, and history filters.
- [x] **Security**: Path traversal filename sanitization, SQL injection prevention on all filter parameters, expired token rejection.
- [x] **Persistence**: Survival of records, fields, child table data, and storage files across session reload.

### NOT TESTED (Marked Per Instructions)
- [ ] **NOT TESTED: Handwritten Kannada Recognition**: Not supported by selected models; per spec, handwritten recognition is not claimed.
- [ ] **NOT TESTED: Real Confidential Scanned Paper RTCs**: No physical or confidential government scans were provided in `/samples`; verified solely against synthetic documents.
- [ ] **NOT TESTED: Multi-Node PostgreSQL Cluster Concurrency**: Verified on single PostgreSQL 19 instance and SQLite StaticPool; distributed multi-node replication was not tested.
