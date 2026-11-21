# Project rules: RTC Digitization Portal

- The source of truth is docs/MASTER_SPEC.md. Re-read the relevant sections before starting any phase.
- Inspect the existing codebase first. Preserve working code. No unrelated refactors.
- Real PaddleOCR only. No mocked OCR, no hardcoded extraction results, no random dashboard stats, no seed documents in the production workflow.
- Never invent missing field values; store null. Never claim a feature works unless you ran it and saw it work.
- Keep raw OCR confidence separate from any extraction/validation confidence. Document how each is computed.
- Documents are never served from public URLs; all file access goes through authenticated, role-checked endpoints.
- All UI strings go through an i18n layer (Kannada + English). Never translate extracted document values.
- UI: formal government portal. Palette #E7F0DC, #597445, #658147, #729762. No gradients, glassmorphism, oversized rounded cards or decorative icons.
- Use environment variables for all config; maintain .env.example.
- At the end of each phase, list what was done, what was tested, and what is incomplete or blocked.