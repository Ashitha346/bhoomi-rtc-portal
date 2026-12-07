import React, { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Check, UploadCloud } from "lucide-react";
import { API_BASE, useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import {
  type UploadConfig,
  formatFileSize,
  getUploaderBadgeInfo,
} from "../utils/uploaderHelpers";

interface UploadedSuccessDoc {
  id: string;
  original_filename: string;
  processing_status: string;
  badge_status?: string;
}

export const UploaderUploadPage: React.FC = () => {
  const { token } = useAuth();
  const { t, language } = useLanguage();
  const navigate = useNavigate();

  const [config, setConfig] = useState<UploadConfig | null>(null);
  const [documentType, setDocumentType] = useState("RTC");
  const [ocrLanguage, setOcrLanguage] = useState("en");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [isUploading, setIsUploading] = useState(false);
  const [uploadPercent, setUploadPercent] = useState(0);
  const [uploadedDoc, setUploadedDoc] = useState<UploadedSuccessDoc | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    fetch(`${API_BASE}/documents/config`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: UploadConfig | null) => {
        if (!cancelled && data) {
          setConfig(data);
          if (data.document_types?.length > 0) {
            setDocumentType((prev) =>
              data.document_types.some((dt) => dt.id === prev) ? prev : data.document_types[0].id
            );
          }
        }
      })
      .catch(() => {
        // Silent fallback if config endpoint is temporarily unreachable
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const maxBytes = config?.max_file_size_bytes ?? 15 * 1024 * 1024;
  const maxMb = Math.round(maxBytes / (1024 * 1024));
  const allowedExts = config?.allowed_extensions ?? [".jpg", ".jpeg", ".png", ".pdf"];
  const minW = config?.min_image_width ?? 200;
  const minH = config?.min_image_height ?? 200;

  const validateAndSelectFile = (file: File | null) => {
    setErrorMsg(null);
    setSelectedFile(null);
    if (!file) return;

    const dotIdx = file.name.lastIndexOf(".");
    const ext = dotIdx >= 0 ? file.name.slice(dotIdx).toLowerCase() : "";
    if (!allowedExts.includes(ext)) {
      setErrorMsg(t.errUnsupportedExt);
      return;
    }

    if (file.size > maxBytes) {
      setErrorMsg(t.errFileTooLarge.replace("{mb}", String(maxMb)));
      return;
    }

    setSelectedFile(file);
  };

  const handleClear = () => {
    setSelectedFile(null);
    setErrorMsg(null);
    setUploadPercent(0);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile || !token || isUploading) return;

    setIsUploading(true);
    setUploadPercent(0);
    setErrorMsg(null);

    const formData = new FormData();
    formData.append("file", selectedFile);
    formData.append("document_type", documentType);
    formData.append("ocr_language", ocrLanguage);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}/documents/upload`);
    xhr.setRequestHeader("Authorization", `Bearer ${token}`);

    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable && evt.total > 0) {
        const pct = Math.min(100, Math.round((evt.loaded / evt.total) * 100));
        setUploadPercent(pct);
      }
    };

    xhr.onload = () => {
      setIsUploading(false);
      let body: Record<string, unknown> = {};
      try {
        body = JSON.parse(xhr.responseText || "{}");
      } catch {
        body = {};
      }

      if (xhr.status >= 200 && xhr.status < 300) {
        setUploadPercent(100);
        setUploadedDoc(body as unknown as UploadedSuccessDoc);
        return;
      }

      const detail = body.detail as
        | { message_en?: string; message_ka?: string }
        | string
        | undefined;
      if (detail && typeof detail === "object") {
        const localized =
          language === "ka"
            ? detail.message_ka || detail.message_en
            : detail.message_en || detail.message_ka;
        setErrorMsg(localized || t.errUploadNetwork);
      } else if (typeof detail === "string") {
        setErrorMsg(detail);
      } else {
        setErrorMsg(t.errUploadNetwork);
      }
    };

    xhr.onerror = () => {
      setIsUploading(false);
      setErrorMsg(t.errUploadNetwork);
    };

    xhr.send(formData);
  };

  const handleUploadAnother = () => {
    setUploadedDoc(null);
    handleClear();
  };

  const fileExtLabel = selectedFile
    ? selectedFile.name.split(".").pop()?.toUpperCase() || "FILE"
    : "";

  const limitsText = t.dropLimitsFormat
    .replace("{exts}", allowedExts.map((e) => e.replace(".", "").toUpperCase()).join(", "))
    .replace("{mb}", String(maxMb))
    .replace("{w}", String(minW))
    .replace("{h}", String(minH));

  const successBadgeLabel = uploadedDoc
    ? uploadedDoc.processing_status === "OCR_PENDING"
      ? t.queuedForOcrBadge
      : getUploaderBadgeInfo(uploadedDoc.badge_status || "OCR_PROCESSING", t).label
    : t.queuedForOcrBadge;

  return (
    <div className="max-w-[1240px] mx-auto px-4 sm:px-8 pt-7 pb-12">
      <h1 className="text-[26px] font-semibold text-brand-900 m-0">
        {t.uploadPageTitle}
      </h1>
      <p className="text-sm text-brand-muted mt-1 mb-[22px]">
        {t.uploadPageLead}
      </p>

      <div className="grid grid-cols-1 lg:grid-cols-[7fr_4fr] gap-4 items-start">
        {/* Left main card */}
        <section className="bg-white border border-brand-border rounded-[8px] p-5 sm:p-[26px]">
          {!uploadedDoc ? (
            <form onSubmit={handleSubmit} noValidate>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-[18px] mb-[22px]">
                <div>
                  <label
                    htmlFor="doc-type"
                    className="block text-sm font-medium text-brand-900 mb-1.5"
                  >
                    {t.uploadTypeLabel}
                  </label>
                  <select
                    id="doc-type"
                    value={documentType}
                    onChange={(e) => setDocumentType(e.target.value)}
                    disabled={isUploading || !config?.document_types?.length}
                    className="w-full h-[44px] border border-brand-border rounded-[6px] px-3 text-[14.5px] text-brand-900 bg-white focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500"
                  >
                    {(config?.document_types || []).map((dt) => (
                      <option key={dt.id} value={dt.id}>
                        {language === "ka" ? dt.label_ka : dt.label_en}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="ocr-lang"
                    className="block text-sm font-medium text-brand-900 mb-1.5"
                  >
                    {t.uploadLangLabel}
                  </label>
                  <select
                    id="ocr-lang"
                    value={ocrLanguage}
                    onChange={(e) => setOcrLanguage(e.target.value)}
                    disabled={isUploading}
                    className="w-full h-[44px] border border-brand-border rounded-[6px] px-3 text-[14.5px] text-brand-900 bg-white focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500"
                  >
                    <option value="en">{t.uploadLangEn}</option>
                    <option value="ka">{t.uploadLangKa}</option>
                    <option value="ka+en">{t.uploadLangMixed}</option>
                  </select>
                  <p className="text-[12.5px] text-brand-muted mt-1.5">
                    {t.uploadLangHint}
                  </p>
                </div>
              </div>

              <input
                ref={fileInputRef}
                type="file"
                accept={allowedExts.join(",")}
                onChange={(e) => validateAndSelectFile(e.target.files?.[0] || null)}
                className="hidden"
              />

              {/* Dropzone */}
              <div
                role="button"
                tabIndex={0}
                onClick={() => !isUploading && fileInputRef.current?.click()}
                onKeyDown={(e) => {
                  if ((e.key === "Enter" || e.key === " ") && !isUploading) {
                    e.preventDefault();
                    fileInputRef.current?.click();
                  }
                }}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOver(true);
                }}
                onDragEnter={(e) => {
                  e.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOver(false);
                  if (!isUploading) {
                    validateAndSelectFile(e.dataTransfer.files?.[0] || null);
                  }
                }}
                className={`border-[1.5px] border-dashed rounded-[8px] text-center px-5 py-10 sm:py-11 cursor-pointer transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 ${
                  dragOver
                    ? "border-brand-700 bg-[#F4F8E4]"
                    : "border-[#AFC66B] bg-[#FAFCF2] hover:border-brand-700 hover:bg-[#F4F8E4]"
                }`}
              >
                <UploadCloud
                  className="w-10 h-10 text-brand-700 mx-auto"
                  strokeWidth={1.6}
                />
                <div className="font-semibold text-[15px] text-brand-900 mt-3 mb-1">
                  {t.dropPrefix}{" "}
                  <span className="text-brand-700 underline underline-offset-2 decoration-[1.5px]">
                    {t.dropBrowse}
                  </span>
                </div>
                <div className="text-[12.5px] text-brand-muted">{limitsText}</div>
              </div>

              {/* Selected File Card */}
              {selectedFile && (
                <div className="mt-3.5 flex items-center gap-3.5 border border-brand-border rounded-[8px] px-4 py-3.5 bg-white">
                  <div className="w-10 h-10 rounded-[6px] bg-[#E3F1D6] text-[#1E5410] flex items-center justify-center text-[11px] font-bold shrink-0">
                    {fileExtLabel}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="font-semibold text-brand-900 break-all text-sm">
                      {selectedFile.name}
                    </div>
                    <div className="text-[12.5px] text-brand-muted mt-0.5">
                      {formatFileSize(selectedFile.size)} · {t.readyToUpload}
                    </div>
                  </div>
                  {!isUploading && (
                    <button
                      type="button"
                      onClick={handleClear}
                      aria-label={t.removeFileAria}
                      className="text-brand-muted hover:text-brand-900 text-[22px] leading-none px-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 rounded"
                    >
                      ×
                    </button>
                  )}
                </div>
              )}

              {/* Validation / Server Error Box */}
              {errorMsg && (
                <div
                  role="alert"
                  className="mt-3 bg-[#FBE4E1] text-[#8E1B10] border-l-[3px] border-[#B42318] rounded-[4px] px-3.5 py-2.5 text-[13px]"
                >
                  {errorMsg}
                </div>
              )}

              {/* Real XHR Progress */}
              {isUploading && (
                <div className="mt-[18px]">
                  <div className="flex justify-between text-[13px] text-brand-900 mb-2">
                    <span>{t.uploadingProgress}</span>
                    <b>{uploadPercent}%</b>
                  </div>
                  <div className="h-2 bg-[#EEF2DD] rounded-[4px] overflow-hidden">
                    <div
                      className="h-full bg-brand-700 transition-all duration-200"
                      style={{ width: `${uploadPercent}%` }}
                    />
                  </div>
                </div>
              )}

              <div className="flex justify-end gap-2.5 mt-[22px]">
                {selectedFile && !isUploading && (
                  <button
                    type="button"
                    onClick={handleClear}
                    className="border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-[18px] py-3 font-medium text-[13px] text-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                  >
                    {t.clearButton}
                  </button>
                )}
                <button
                  type="submit"
                  disabled={!selectedFile || isUploading}
                  className="bg-brand-700 hover:bg-brand-900 disabled:bg-[#B9C9A8] disabled:cursor-not-allowed text-white rounded-[6px] px-[22px] py-3 font-semibold text-sm min-w-[160px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-brand-500 transition-colors"
                >
                  {t.uploadSubmitButton}
                </button>
              </div>
            </form>
          ) : (
            /* Success View */
            <div className="text-center py-6 px-2">
              <div className="w-[52px] h-[52px] rounded-full bg-[#E3F1D6] text-brand-700 flex items-center justify-center mx-auto mb-3.5">
                <Check className="w-6 h-6" strokeWidth={2.4} />
              </div>
              <h2 className="text-[18px] font-semibold text-brand-900 mb-1.5">
                {t.uploadDoneTitle}
              </h2>
              <p className="text-sm text-brand-muted m-0">{t.uploadDoneSubtitle}</p>

              <div className="inline-grid grid-cols-[auto_auto] gap-x-[22px] gap-y-2 text-left my-5 text-[13.5px]">
                <span className="text-brand-muted">{t.uploadDoneFile}</span>
                <b className="font-semibold text-brand-900 break-all">
                  {uploadedDoc.original_filename}
                </b>
                <span className="text-brand-muted">{t.uploadDoneId}</span>
                <b className="font-mono font-medium text-brand-900 break-all">
                  {uploadedDoc.id}
                </b>
                <span className="text-brand-muted">{t.uploadDoneStatus}</span>
                <div>
                  <span className="inline-block px-2.5 py-[3px] rounded-[4px] text-xs font-semibold bg-[#FFF3CD] text-[#7A5200]">
                    {successBadgeLabel}
                  </span>
                </div>
              </div>

              <div className="flex flex-wrap justify-center gap-2.5">
                <button
                  type="button"
                  onClick={handleUploadAnother}
                  className="border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-[18px] py-3 font-medium text-[13px] text-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                >
                  {t.uploadAnotherButton}
                </button>
                <button
                  type="button"
                  onClick={() => navigate("/uploader/dashboard")}
                  className="bg-brand-700 hover:bg-brand-900 text-white rounded-[6px] px-[22px] py-3 font-semibold text-sm min-w-[160px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-brand-500"
                >
                  {t.viewInDashboardButton}
                </button>
              </div>
            </div>
          )}
        </section>

        {/* Right Side Info Cards */}
        <div className="grid gap-4">
          <section className="bg-white border border-brand-border rounded-[8px] p-5 sm:p-[26px]">
            <h2 className="text-base font-semibold text-brand-900 mb-3.5">
              {t.tipsTitle}
            </h2>
            <ul className="space-y-3 text-[13.5px] leading-[1.5] text-brand-900">
              {[t.tip1, t.tip2, t.tip3, t.tip4].map((tip, i) => (
                <li key={i} className="relative pl-6">
                  <span
                    className="absolute left-[2px] top-[6px] w-[9px] h-[5px] border-l-2 border-b-2 border-brand-700 -rotate-45"
                    aria-hidden="true"
                  />
                  {tip}
                </li>
              ))}
            </ul>
          </section>

          <section className="bg-white border border-brand-border rounded-[8px] p-5 sm:p-[26px]">
            <h2 className="text-base font-semibold text-brand-900 mb-3.5">
              {t.nextStepsTitle}
            </h2>
            <ol className="space-y-3.5 text-[13.5px] leading-[1.5]">
              {[
                { num: 1, title: t.nextStep1Title, desc: t.nextStep1Desc },
                { num: 2, title: t.nextStep2Title, desc: t.nextStep2Desc },
                { num: 3, title: t.nextStep3Title, desc: t.nextStep3Desc },
              ].map((step) => (
                <li key={step.num} className="relative pl-[34px]">
                  <span
                    className="absolute left-0 top-0 w-[22px] h-[22px] rounded-full bg-brand-surface border border-brand-border text-xs font-semibold text-brand-900 flex items-center justify-center"
                    aria-hidden="true"
                  >
                    {step.num}
                  </span>
                  <b className="block font-semibold text-brand-900">{step.title}</b>
                  <span className="text-brand-muted">{step.desc}</span>
                </li>
              ))}
            </ol>
            <div className="text-[12.5px] text-brand-muted mt-3">
              {t.trackProgressPrefix}{" "}
              <Link
                to="/uploader/dashboard"
                className="text-brand-700 font-semibold hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 rounded"
              >
                {t.navDashboard}
              </Link>
              .
            </div>
          </section>
        </div>
      </div>
    </div>
  );
};
