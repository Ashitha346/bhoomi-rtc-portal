import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { X } from "lucide-react";
import { API_BASE, useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import {
  type DocumentTypeOption,
  type UploaderDocumentDetail,
  downloadOriginalDocument,
  formatDateIST,
  formatFileSize,
  getDocumentTypeDisplay,
  getUploaderBadgeInfo,
} from "../utils/uploaderHelpers";

interface DocumentDetailDrawerProps {
  documentId: string | null;
  onClose: () => void;
  showFailureActions?: boolean;
  documentTypes?: DocumentTypeOption[];
}

export const DocumentDetailDrawer: React.FC<DocumentDetailDrawerProps> = ({
  documentId,
  onClose,
  showFailureActions = true,
  documentTypes = [],
}) => {
  const { token } = useAuth();
  const { t, language } = useLanguage();
  const navigate = useNavigate();

  const [detail, setDetail] = useState<UploaderDocumentDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  useEffect(() => {
    if (!documentId || !token) {
      setDetail(null);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    setDownloadError(null);

    fetch(`${API_BASE}/documents/${documentId}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(async (res) => {
        if (!res.ok) {
          throw new Error(t.loadErrorMsg);
        }
        return res.json();
      })
      .then((data: UploaderDocumentDetail) => {
        if (!cancelled) {
          setDetail(data);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setLoadError(t.loadErrorMsg);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [documentId, token, t.loadErrorMsg]);

  useEffect(() => {
    if (!documentId) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [documentId, onClose]);

  const isOpen = Boolean(documentId);

  const handleDownload = async () => {
    if (!token || !detail) return;
    setDownloading(true);
    setDownloadError(null);
    try {
      await downloadOriginalDocument(token, detail.id, detail.original_filename);
    } catch {
      setDownloadError(t.errDownloadFailed);
    } finally {
      setDownloading(false);
    }
  };

  const getStepLabel = (key: string): string => {
    switch (key) {
      case "uploaded":
        return t.tlUploaded;
      case "ocr_processing":
        return t.tlOcrProcessing;
      case "ocr_completed":
        return t.tlOcrCompleted;
      case "ocr_failed":
        return t.tlOcrFailed;
      case "awaiting_verification":
        return t.tlAwaitingVerification;
      case "verified":
        return t.tlVerified;
      default:
        return key;
    }
  };

  const getStepSubtitle = (
    stepKey: string,
    state: string,
    timestamp?: string | null
  ): string => {
    if (timestamp) return formatDateIST(timestamp, language, true);
    if (state === "current") return t.tlInProgress;
    if (stepKey === "verified") return t.tlNotYetVerified;
    return t.tlNotStarted;
  };

  const badge = detail ? getUploaderBadgeInfo(detail.badge_status, t) : null;
  const friendlyFailure =
    detail && showFailureActions && detail.badge_status === "FAILED"
      ? language === "ka"
        ? detail.failure_message_ka || detail.failure_message_en
        : detail.failure_message_en || detail.failure_message_ka
      : null;

  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 bg-[#063B00]/25 z-40"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        role="dialog"
        aria-modal="true"
        aria-label={detail?.original_filename || t.colDocument}
        className={`fixed top-0 right-0 bottom-0 w-full max-w-[440px] bg-white border-l border-brand-border z-50 flex flex-col transition-transform duration-200 ${
          isOpen ? "translate-x-0" : "translate-x-full pointer-events-none"
        }`}
      >
        <div className="px-6 py-[22px] border-b border-brand-border flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-[15px] font-semibold text-brand-900 break-all mb-2">
              {loading ? "…" : detail?.original_filename || ""}
            </h3>
            {badge && (
              <span
                className={`inline-block px-2.5 py-[3px] rounded-[4px] text-xs font-semibold whitespace-nowrap ${badge.className}`}
              >
                {badge.label}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.btnCancel}
            className="p-1 text-brand-muted hover:text-brand-900 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="px-6 py-[22px] overflow-y-auto flex-1">
          {loading && (
            <div className="space-y-4 animate-pulse">
              <div className="h-4 bg-brand-surface rounded w-2/3" />
              <div className="h-4 bg-brand-surface rounded w-1/2" />
              <div className="h-24 bg-brand-surface rounded" />
            </div>
          )}

          {loadError && !loading && (
            <div className="bg-[#FBE4E1] text-[#8E1B10] rounded-[6px] px-3.5 py-3 text-[13px]">
              {loadError}
            </div>
          )}

          {detail && !loading && (
            <>
              {friendlyFailure && (
                <div className="bg-[#FBE4E1] text-[#8E1B10] rounded-[6px] px-3.5 py-3 text-[13px] mb-[22px]">
                  {friendlyFailure}
                </div>
              )}

              {downloadError && (
                <div className="bg-[#FBE4E1] text-[#8E1B10] rounded-[6px] px-3.5 py-3 text-[13px] mb-4">
                  {downloadError}
                </div>
              )}

              <div className="grid grid-cols-2 gap-x-5 gap-y-4 mb-6">
                <div>
                  <div className="text-[11.5px] tracking-[0.04em] uppercase text-brand-muted font-semibold">
                    {t.drawerDocIdLabel}
                  </div>
                  <div className="mt-1 text-[13px] font-mono text-brand-900 break-all">
                    {detail.id}
                  </div>
                </div>
                <div>
                  <div className="text-[11.5px] tracking-[0.04em] uppercase text-brand-muted font-semibold">
                    {t.drawerTypeLabel}
                  </div>
                  <div className="mt-1 text-[13.5px] text-brand-900">
                    {getDocumentTypeDisplay(detail.document_type, t, language, documentTypes)}
                  </div>
                </div>
                <div>
                  <div className="text-[11.5px] tracking-[0.04em] uppercase text-brand-muted font-semibold">
                    {t.drawerUploadedLabel}
                  </div>
                  <div className="mt-1 text-[13.5px] text-brand-900">
                    {formatDateIST(detail.uploaded_at, language, true)}
                  </div>
                </div>
                {detail.verified_at && (
                  <div>
                    <div className="text-[11.5px] tracking-[0.04em] uppercase text-brand-muted font-semibold">
                      {t.drawerVerifiedLabel}
                    </div>
                    <div className="mt-1 text-[13.5px] text-brand-900">
                      {formatDateIST(detail.verified_at, language, true)}
                    </div>
                  </div>
                )}
                <div>
                  <div className="text-[11.5px] tracking-[0.04em] uppercase text-brand-muted font-semibold">
                    {t.drawerSizeLabel}
                  </div>
                  <div className="mt-1 text-[13.5px] text-brand-900">
                    {formatFileSize(detail.file_size)}
                  </div>
                </div>
              </div>

              <div className="text-[11.5px] tracking-[0.04em] uppercase text-brand-muted font-semibold">
                {t.drawerProgressLabel}
              </div>

              <ul className="mt-3 space-y-0">
                {detail.timeline.map((step, idx) => {
                  const isLast = idx === detail.timeline.length - 1;
                  const dotClass =
                    step.state === "failed"
                      ? "bg-[#D9645A]"
                      : step.state === "done"
                      ? "bg-brand-700"
                      : "bg-white border-2 border-brand-border";

                  return (
                    <li
                      key={step.key}
                      className="relative pl-7 pb-[18px] text-[13px] text-brand-900"
                    >
                      <span
                        className={`absolute left-[5px] top-[4px] w-[10px] h-[10px] rounded-full z-10 ${dotClass}`}
                        aria-hidden="true"
                      />
                      {!isLast && (
                        <span
                          className="absolute left-[9px] top-[16px] bottom-[-2px] w-[2px] bg-brand-border"
                          aria-hidden="true"
                        />
                      )}
                      <div className="font-medium">{getStepLabel(step.key)}</div>
                      <small className="block text-brand-muted text-xs mt-0.5">
                        {getStepSubtitle(step.key, step.state, step.timestamp)}
                      </small>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </div>

        {detail && !loading && (
          <div className="px-6 py-4 border-t border-brand-border flex items-center gap-2.5">
            {showFailureActions && detail.badge_status === "FAILED" && (
              <button
                type="button"
                onClick={() => {
                  onClose();
                  navigate("/uploader/upload");
                }}
                className="flex-1 bg-brand-700 hover:bg-brand-900 text-white font-semibold text-sm py-2.5 px-4 rounded-[6px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 transition-colors"
              >
                {t.btnUploadAgain}
              </button>
            )}
            <button
              type="button"
              onClick={handleDownload}
              disabled={downloading}
              className="flex-1 border border-brand-border bg-white hover:border-brand-500 text-brand-900 font-medium text-[13px] py-2.5 px-4 rounded-[6px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:opacity-60 transition-colors"
            >
              {t.btnDownloadOriginal}
            </button>
          </div>
        )}
      </aside>
    </>
  );
};
