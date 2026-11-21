# MASTER DEVELOPMENT PROMPT
## Intelligent Land Record Digitization and Validation System
### Government Administration Portal – RTC Digitization Module

Act as a senior software architect, full-stack developer, AI/OCR engineer and UI/UX designer. I want you to develop a professional, functional, end-to-end **Intelligent Land Record Digitization and Validation System** based on the workflow and requirements below.

This is a government-facing land-record digitization platform. It must look and behave like a professional administrative application, not a generic AI-generated dashboard or a college project prototype.

Do not just provide suggestions or a development plan. Inspect the existing codebase, understand its current architecture and implement the required functionality while preserving working components.

---

# 1. PROJECT OBJECTIVE

Develop an AI-powered system that digitizes Karnataka land records (RTC/Pahani) using PaddleOCR, extracts important information, assigns confidence scores and enables human verification of uncertain information.

The initial implementation will support **RTC documents only**.

The system must support:
- Kannada and English interfaces.
- Kannada and English RTC document recognition wherever supported by the OCR model.
- Government employee authentication.
- Document upload and secure storage.
- Automated OCR processing.
- Structured information extraction.
- Confidence-based verification.
- Human correction and approval.
- Individual dashboards for uploaders and verifiers.
- Database-backed document management.
- Complete processing and verification history.

The application must work with actual uploaded documents, not randomly generated demonstration records.

# 2. USER ROLES

There are two primary government-side user roles.

## A. Document Uploader / Administrator

The uploader is a government employee responsible for uploading RTC documents.

### Authentication
- Login using the government-issued employee ID and password.
- No public registration.
- Authentication must be connected to the backend.
- Implement role-based access control.
- Employees should only access the functions permitted for their role.

### Upload workflow

1. The employee logs in.
2. Opens the document upload section.
3. Selects the document type.
4. Initially, only RTC/Pahani should be available.
5. Selects the RTC image or PDF from their device.
6. The system validates the uploaded file.
7. If the file is invalid, corrupted, unsupported or unreadable, display an appropriate error and request re-upload.
8. If valid, upload the original document to persistent storage.
9. Store its metadata and uploader information in the database.
10. Create a document processing record.
11. Send the document to the OCR processing pipeline.

Supported formats should include JPG, JPEG, PNG and PDF.

Validate file size, file extension, MIME type, image dimensions and file integrity.

Do not silently accept invalid documents.

### Uploader dashboard

Provide an individual dashboard displaying:

- Total documents uploaded.
- Documents uploaded today.
- Documents uploaded this week.
- Documents uploaded this month.
- Documents successfully processed.
- Documents currently processing.
- Documents pending OCR.
- Failed uploads or processing failures.

Provide a document history table containing:

- Document ID.
- Document type.
- Original filename.
- Upload date and time.
- Processing status.
- Current workflow status.

The dashboard must retrieve actual statistics from the database.

An uploader should not be able to modify extracted information or approve verification results.

---

# 3. DOCUMENT STORAGE AND OCR PROCESSING

Once a valid document is uploaded:

1. Store the original image/PDF in persistent file storage.
2. Store its metadata and storage reference in PostgreSQL.
3. Create a processing job.
4. Send the document to the PaddleOCR integration.
5. Extract text while preserving page information and text positions wherever available.
6. Identify the relevant RTC information.
7. Map the extracted information to the predefined fields.
8. Generate field-level confidence scores.
9. Save the OCR output and structured extraction results in the database.
10. Make the document available in the verifier dashboard.

Use PaddleOCR as the actual OCR engine.

Do not create a fake OCR function or hardcode extracted values.

Important distinction:
PaddleOCR performs text recognition. The application must separately map recognized text into the predefined RTC fields using appropriate extraction logic.

Use OpenCV preprocessing where appropriate for:
- Image orientation correction.
- Noise reduction.
- Contrast enhancement.
- Image resizing.
- Skew correction.
- Document readability checks.

Support scanned images and PDF pages.

For PDFs, process pages individually and maintain page references.

Use Kannada and English language recognition support where available in the selected PaddleOCR model.

Do not claim that handwritten Kannada recognition is fully supported unless it has been implemented and validated.

OCR processing should not block the user's browser session. Implement an appropriate background processing workflow with processing statuses and error handling.

---

# 4. SIX PREDEFINED RTC EXTRACTION FIELDS

For the first version, restrict structured extraction to the following six essential field groups.

Do not unnecessarily expand the initial schema.

### Field 1: Survey Number and Hissa Number
Kannada: ಸರ್ವೆ ಸಂಖ್ಯೆ ಮತ್ತು ಹಿಸ್ಸಾ ಸಂಖ್ಯೆ

Extract:
- Survey Number.
- Hissa Number.

### Field 2: Landowner Name
Kannada: ಮಾಲೀಕರ ಹೆಸರು

Extract:
- Recorded landowner name.
- Support multiple owners if present.

### Field 3: Total Land Extent
Kannada: ಒಟ್ಟು ಜಮೀನಿನ ವಿಸ್ತೀರ್ಣ

Extract:
- Total land extent.
- Acres.
- Guntas.

Preserve the original measurement as printed in the document.

Do not perform conversions that could introduce incorrect values.

### Field 4: Village / Hobli / Taluk
Kannada: ಗ್ರಾಮ / ಹೋಬಳಿ / ತಾಲ್ಲೂಕು

Extract:
- Village.
- Hobli.
- Taluk.

### Field 5: Mutation Number
Kannada: ಮ್ಯುಟೇಶನ್ ಸಂಖ್ಯೆ

Extract:
- Mutation/MR number.
- Preserve the original number and formatting.

If no mutation number is available, return null.

### Field 6: Crop Name and Cultivated Area
Kannada: ಬೆಳೆಯ ಹೆಸರು ಮತ್ತು ಸಾಗುವಳಿ ವಿಸ್ತೀರ್ಣ

Extract:
- Crop name.
- Cultivated area.

Support multiple crop entries if present.

### Extraction rules

- Every field must be extracted independently.
- Missing information must be stored as null.
- Never invent missing values.
- Preserve the original OCR text.
- Store the normalized extracted value separately.
- Support Kannada and English values.
- Store page references and text positions wherever possible.
- Support multiple owners and crops without losing information.

Use a structured JSON response from the extraction layer.

---

# 5. CONFIDENCE SCORING AND VERIFICATION LOGIC

Every extracted field must have an individual confidence score.

Use the following workflow:

**Confidence below 40%:**
- Mandatory human verification.
- Clearly highlight the field.
- Do not allow automatic approval.

**Confidence of 40% or above:**
- Display the extracted value for human review.
- Allow the verifier to correct incorrect information.
- Do not automatically treat the value as legally verified.

Important:
Do not fabricate confidence scores.

Use genuine OCR confidence information wherever available. If additional extraction or validation confidence is calculated, keep it separate from the raw OCR confidence and document how it is calculated.

A missing field should not receive an artificially high confidence score.

The final verification status must be independent of OCR confidence.

---

# 6. VERIFIER MODULE

The verifier is responsible for reviewing OCR-extracted information and correcting errors.

### Verifier workflow

1. The verifier logs in using their government employee credentials.
2. Opens the verification dashboard.
3. Views documents assigned or available for verification.
4. Opens a pending document.
5. Sees the original uploaded RTC document on one side.
6. Sees the structured OCR-extracted information on the other side.
7. Reviews each field.
8. Corrects inaccurate values wherever necessary.
9. Reviews all six field groups.
10. Submits the verification.
11. The final corrected information is saved in the database.

### Verification interface

The original RTC document and extracted information must be visible side by side.

Left panel:
- Original uploaded document.
- Zoom controls.
- Fit-to-screen option.
- Page navigation for PDFs.
- Image scrolling.

Right panel:
- Survey Number and Hissa Number.
- Landowner Name.
- Total Land Extent.
- Village / Hobli / Taluk.
- Mutation Number.
- Crop Name and Cultivated Area.

Each field should display:
- Extracted value.
- OCR confidence.
- Verification status.
- Editable input for correction.

Use clear visual indicators for low-confidence fields.

The verifier must be able to edit extracted values before submitting.

Provide the following actions:
- Save as Draft.
- Submit Verification.
- Return for Reprocessing, where appropriate.

Do not allow a document to be marked verified without completing the required verification workflow.

---

# 7. VERIFIER DASHBOARD

Create an individual verifier dashboard with real database-backed analytics.

Display:
- Total documents assigned.
- Pending verification.
- Verified documents.
- Documents requiring correction.
- Documents processed today.
- Average verification time, if sufficient data is available.

Provide filters for:
- Date.
- Document status.
- Uploading employee.
- Document ID.

Provide a verification history table containing:
- Document ID.
- Original filename.
- Upload date.
- Verification date.
- Verification status.
- Assigned verifier.

Only display statistics that can actually be calculated from stored data.

---

# 8. DATABASE AND BACKEND

Use a proper relational database design.

PostgreSQL is preferred.

The database must maintain:

### Employee table
- Employee ID.
- Name.
- Password hash.
- Role.
- Account status.
- Created date.

### Documents table
- Document ID.
- Document type.
- Original filename.
- Storage path/reference.
- MIME type.
- File size.
- Uploaded by.
- Upload timestamp.
- Processing status.
- Verification status.

### OCR results table
- Document ID.
- Extracted raw text.
- Language detected.
- Processing timestamp.
- OCR engine/model information.
- Processing error, if any.

### Extracted RTC information
- Document ID.
- Survey number.
- Hissa number.
- Landowner information.
- Land extent.
- Village.
- Hobli.
- Taluk.
- Mutation number.
- Crop information.

### Field confidence table or equivalent structured design
- Field name.
- Extracted value.
- OCR confidence.
- Normalized value.
- Corrected value.
- Verification status.

### Verification history
- Document ID.
- Verifier ID.
- Previous value.
- Corrected value.
- Verification timestamp.
- Action performed.
- Remarks, if provided.

Use appropriate foreign keys, indexes and relationships.

Avoid storing multiple owners or crops as comma-separated strings.

Use child tables or an appropriate normalized JSON structure.

Maintain the original document separately from the corrected structured data.

---

# 9. AUDIT TRAIL AND SECURITY

This is a government-facing application involving sensitive land records.

Implement:

- Secure authentication.
- Password hashing.
- Role-based authorization.
- Protected document access.
- Backend validation.
- File upload security.
- Audit logs.
- Verification history.
- Secure API endpoints.

Every important action must be traceable.

The system should record:
- Who uploaded the document.
- When it was uploaded.
- When OCR processing started and completed.
- Who verified it.
- What values were corrected.
- When verification was completed.

Never expose sensitive document files through unrestricted public URLs.

---

# 10. BILINGUAL APPLICATION

The entire user interface must support:

1. Kannada.
2. English.

Provide a language toggle in the application header.

The selected language should apply consistently to:
- Navigation.
- Dashboard.
- Login page.
- Upload page.
- Verification page.
- Form labels.
- Buttons.
- Status messages.
- Error messages.
- Tables.

Use proper Kannada translations.

Do not translate actual extracted landowner names, survey numbers or original document values automatically.

The original document content must be preserved.

---

# 11. UI/UX DESIGN DIRECTION

This is one of the most important requirements.

I do not want a generic AI-generated interface.

Avoid:
- Excessive rounded cards.
- Random pastel colour palettes.
- Purple and blue AI gradients.
- Glassmorphism.
- Unnecessary animations.
- Oversized headings.
- Excessive empty space.
- Decorative icons everywhere.
- Dashboard cards that look like a generic SaaS template.

### Visual direction

Create a professional government administrative portal.

Use a restrained, formal colour palette inspired by the following reference:

- Light background: #E7F0DC
- Primary dark green: #597445
- Secondary green: #658147
- Supporting green: #729762

Use these colours thoughtfully, not as large decorative blocks.

Design principles:
- Clean white or subtle neutral working surfaces.
- Restrained green navigation and action colours.
- Clear typography.
- Proper alignment and spacing.
- Structured tables.
- Thin borders.
- Professional form controls.
- Readable data presentation.
- Consistent Kannada typography.
- Clear status indicators.

The application should feel suitable for use in a district land records office.

It should be professional, respectful, practical and easy for government employees to operate.

Prioritize usability over decoration.

The verifier interface must prioritize document readability and efficient data correction.

---

# 12. TECHNICAL IMPLEMENTATION

Inspect the existing project before selecting or changing technologies.

Preserve the existing working stack and code wherever possible.

If the existing architecture matches the following, continue using it:

Frontend:
- React.
- TypeScript.
- Tailwind CSS.

Backend:
- Python.
- FastAPI.

Database:
- PostgreSQL.

OCR:
- PaddleOCR.

Image processing:
- OpenCV.

Use appropriate libraries for PDF processing and background tasks.

Implement clean separation between:
- Frontend.
- Backend APIs.
- Authentication.
- Document storage.
- OCR processing.
- Structured extraction.
- Verification.
- Database access.

Use environment variables for configuration.

Provide a proper .env.example file.

Do not hardcode passwords, API keys or production credentials.

If an existing database or authentication system is already implemented, inspect and reuse it rather than creating a conflicting replacement.

---

# 13. DOCUMENT PROCESSING STATUSES

Implement a clear document lifecycle:

1. UPLOADED
2. VALIDATING
3. OCR_PENDING
4. OCR_PROCESSING
5. EXTRACTION_COMPLETED
6. PENDING_VERIFICATION
7. UNDER_VERIFICATION
8. VERIFIED
9. PROCESSING_FAILED
10. REUPLOAD_REQUIRED

Use appropriate status transitions.

The uploader and verifier dashboards must reflect the actual status stored in the database.

Do not display fake progress or pretend OCR has completed when it has not.

---

# 14. IMPLEMENTATION REQUIREMENTS

Follow this order:

**Phase 1 – Inspect**
- Examine the complete existing codebase.
- Identify existing frontend, backend, database and authentication implementations.
- Identify incomplete or broken components.
- Preserve working code.
- Avoid unnecessary rewrites.

**Phase 2 – Database and Authentication**
- Implement the database schema.
- Connect employee authentication.
- Implement uploader and verifier roles.
- Protect routes and APIs.

**Phase 3 – Upload Workflow**
- Implement document type selection.
- Implement file upload.
- Validate files.
- Store original documents persistently.
- Save metadata in PostgreSQL.

**Phase 4 – OCR Integration**
- Integrate actual PaddleOCR.
- Process uploaded images and PDF pages.
- Extract text.
- Map the six predefined field groups.
- Calculate and store confidence scores.
- Handle OCR failures properly.

**Phase 5 – Verifier Workflow**
- Build side-by-side document review.
- Implement editable extracted fields.
- Implement confidence indicators.
- Implement mandatory review for fields below 40%.
- Save corrected values.
- Maintain audit history.

**Phase 6 – Dashboards**
- Implement uploader analytics.
- Implement verifier analytics.
- Connect all statistics to actual database queries.

**Phase 7 – Final Integration**
- Test the entire workflow from login to verified record.
- Test Kannada and English interface switching.
- Test different document formats.
- Test OCR failures.
- Test low-confidence fields.
- Test database persistence.
- Test role restrictions.

---

# 15. STRICT DEVELOPMENT RULES

1. Do not create a frontend-only prototype.
2. Do not use hardcoded OCR extraction results.
3. Do not use random dashboard statistics.
4. Do not use fake document records in the production workflow.
5. Do not replace PaddleOCR with a simulated OCR function.
6. Do not invent missing land-record information.
7. Do not mark documents verified automatically.
8. Do not remove existing working functionality without justification.
9. Do not introduce unnecessary dependencies.
10. Do not make unrelated changes to the codebase.
11. Do not leave critical buttons non-functional.
12. Do not create duplicate database models or API endpoints.
13. Handle errors gracefully and display understandable messages.
14. Ensure that uploaded documents and corrected data remain available after application restart.
15. Never claim a feature is implemented unless it actually works.

If an external government API or database is unavailable, design a clean integration interface but do not fabricate a successful government integration.

If any requirement cannot be completed because of missing credentials, external services or dependencies, clearly explain the limitation and implement the parts that can be completed.

---

# FINAL EXPECTATION

I want a working government-side RTC digitization platform with two user roles:

**Uploader → Uploads RTC document → Document stored → PaddleOCR processing → Structured extraction → Confidence scoring → Verifier → Human correction → Final verified record stored in database.**

The application must have a professional government-oriented interface, proper bilingual support, reliable document storage, genuine OCR processing and a complete verification workflow.

Start by inspecting the existing repository. Then implement the application systematically.

Do not stop after generating a plan or creating UI screens. Continue until the complete achievable workflow is functional.

At the end, provide:
- Implemented features.
- Database schema and migrations.
- API endpoints.
- OCR integration details.
- Environment setup instructions.
- Commands to run frontend and backend.
- Known limitations and pending external integrations.
- A checklist of the complete workflow tested successfully.