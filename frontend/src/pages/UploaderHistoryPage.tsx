import React, { useCallback, useEffect, useState } from "react";
import { Search } from "lucide-react";
import { API_BASE, useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import { DocumentDetailDrawer } from "../components/DocumentDetailDrawer";
import {
  type DocumentTypeOption,
  type UploadConfig,
  type UploaderDocumentItem,
  formatDateIST,
  formatFileSize,
  getDocumentTypeDisplay,
  getUploaderBadgeInfo,
} from "../utils/uploaderHelpers";

type HistorySortKey = "name" | "uploaded" | "verified" | "size";

export const UploaderHistoryPage: React.FC = () => {
  const { token } = useAuth();
  const { t, language } = useLanguage();

  const [documents, setDocuments] = useState<UploaderDocumentItem[]>([]);
  const [totalDocs, setTotalDocs] = useState(0);

  const [searchInput, setSearchInput] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [docType, setDocType] = useState("ALL");
  const [documentTypes, setDocumentTypes] = useState<DocumentTypeOption[]>([]);

  const [sortBy, setSortBy] = useState<HistorySortKey>("verified");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const pageSize = 8;

  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchInput.trim());
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const fetchHistory = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const params = new URLSearchParams({
        status_group: "verified",
        page: String(page),
        page_size: String(pageSize),
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      if (debouncedQuery) params.set("q", debouncedQuery);
      if (dateFrom) params.set("date_from", dateFrom);
      if (dateTo) params.set("date_to", dateTo);
      if (docType !== "ALL") params.set("document_type", docType);

      const res = await fetch(`${API_BASE}/documents?${params.toString()}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new Error(t.loadErrorMsg);
      }
      const data = await res.json();
      setDocuments(data.items || []);
      setTotalDocs(data.total || 0);
    } catch {
      setErrorMsg(t.loadErrorMsg);
    } finally {
      setLoading(false);
    }
  }, [token, page, sortBy, sortDir, debouncedQuery, dateFrom, dateTo, docType, t.loadErrorMsg]);

  useEffect(() => {
    fetchHistory();
  }, [fetchHistory]);

  useEffect(() => {
    if (!token) return;
    fetch(`${API_BASE}/documents/config`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: UploadConfig | null) => {
        if (data?.document_types) setDocumentTypes(data.document_types);
      })
      .catch(() => {});
  }, [token]);

  const handleSort = (col: HistorySortKey) => {
    if (sortBy === col) {
      setSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(col);
      setSortDir(col === "name" ? "asc" : "desc");
    }
    setPage(1);
  };

  const handleResetFilters = () => {
    setSearchInput("");
    setDebouncedQuery("");
    setDateFrom("");
    setDateTo("");
    setDocType("ALL");
    setPage(1);
  };

  const hasActiveFilters = Boolean(
    debouncedQuery || dateFrom || dateTo || docType !== "ALL"
  );

  const countText =
    totalDocs === 1
      ? t.verifiedDocCountSingular.replace("{n}", "1")
      : t.verifiedDocCountPlural.replace("{n}", String(totalDocs));

  const totalPages = Math.max(1, Math.ceil(totalDocs / pageSize));
  const startIdx = totalDocs === 0 ? 0 : (page - 1) * pageSize + 1;
  const endIdx = Math.min(totalDocs, page * pageSize);

  const columns: Array<{ key: HistorySortKey; label: string }> = [
    { key: "name", label: t.colDocument },
    { key: "uploaded", label: t.colUploaded },
    { key: "verified", label: t.colVerified },
    { key: "size", label: t.colFileSize },
  ];

  return (
    <div className="max-w-[1240px] mx-auto px-4 sm:px-8 pt-7 pb-12">
      <div className="mb-5">
        <h1 className="text-[26px] font-semibold text-brand-900 m-0">
          {t.historyPageTitle}
        </h1>
        <p className="text-sm text-brand-muted mt-1 m-0">{t.historyPageLead}</p>
      </div>

      <section className="bg-white border border-brand-border rounded-[8px] p-4 sm:p-[26px]">
        {/* Filter Toolbar */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1fr_150px_150px_170px] gap-3 mb-4 items-end">
          <div className="relative">
            <label
              htmlFor="hist-search"
              className="block text-xs font-semibold tracking-[0.04em] uppercase text-brand-muted mb-1.5"
            >
              {t.filterSearchLabel}
            </label>
            <Search className="w-4 h-4 text-brand-muted absolute left-3 bottom-[11px]" />
            <input
              id="hist-search"
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={t.filterSearchPlaceholder}
              className="terra-login-input w-full h-[40px] border border-brand-border rounded-[6px] pl-9 pr-3 text-[13.5px] text-brand-900 bg-white focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500"
            />
          </div>

          <div>
            <label
              htmlFor="hist-from"
              className="block text-xs font-semibold tracking-[0.04em] uppercase text-brand-muted mb-1.5"
            >
              {t.filterFromLabel}
            </label>
            <input
              id="hist-from"
              type="date"
              value={dateFrom}
              onChange={(e) => {
                setDateFrom(e.target.value);
                setPage(1);
              }}
              className="terra-login-input w-full h-[40px] border border-brand-border rounded-[6px] px-3 text-[13.5px] text-brand-900 bg-white focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500"
            />
          </div>

          <div>
            <label
              htmlFor="hist-to"
              className="block text-xs font-semibold tracking-[0.04em] uppercase text-brand-muted mb-1.5"
            >
              {t.filterToLabel}
            </label>
            <input
              id="hist-to"
              type="date"
              value={dateTo}
              onChange={(e) => {
                setDateTo(e.target.value);
                setPage(1);
              }}
              className="terra-login-input w-full h-[40px] border border-brand-border rounded-[6px] px-3 text-[13.5px] text-brand-900 bg-white focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500"
            />
          </div>

          <div>
            <label
              htmlFor="hist-type"
              className="block text-xs font-semibold tracking-[0.04em] uppercase text-brand-muted mb-1.5"
            >
              {t.filterDocTypeLabel}
            </label>
            <select
              id="hist-type"
              value={docType}
              onChange={(e) => {
                setDocType(e.target.value);
                setPage(1);
              }}
              className="w-full h-[40px] border border-brand-border rounded-[6px] px-3 text-[13.5px] text-brand-900 bg-white focus:outline-none focus:border-brand-700 focus:ring-2 focus:ring-brand-500"
            >
              <option value="ALL">{t.filterAllTypes}</option>
              {documentTypes.map((dt) => (
                <option key={dt.id} value={dt.id}>
                  {language === "ka" ? dt.label_ka : dt.label_en}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap justify-between items-center gap-2 mb-2">
          <span className="text-[13px] text-brand-muted">{countText}</span>
          <button
            type="button"
            onClick={handleResetFilters}
            className="border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-3 py-1.5 font-medium text-[13px] text-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
          >
            {t.resetFiltersButton}
          </button>
        </div>

        {/* Table / Loading / Error / Empty */}
        {errorMsg ? (
          <div className="py-10 text-center space-y-3">
            <p className="text-sm text-[#8E1B10]">{errorMsg}</p>
            <button
              type="button"
              onClick={fetchHistory}
              className="border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-4 py-2 text-xs font-medium text-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              {t.retryButton}
            </button>
          </div>
        ) : loading && documents.length === 0 ? (
          <div className="space-y-3 py-4 animate-pulse">
            {Array.from({ length: 5 }).map((_, idx) => (
              <div key={idx} className="h-11 bg-brand-surface rounded" />
            ))}
          </div>
        ) : documents.length === 0 ? (
          <div className="text-center py-10 text-brand-muted text-sm">
            <b className="block text-brand-900 mb-1">{t.emptyHistoryTitle}</b>
            <span>
              {hasActiveFilters ? t.emptyHistoryFiltered : t.emptyHistoryNone}
            </span>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  {columns.map((col) => {
                    const arrow =
                      sortBy === col.key ? (sortDir === "asc" ? "↑" : "↓") : "↕";
                    return (
                      <th
                        key={col.key}
                        onClick={() => handleSort(col.key)}
                        className="text-left text-[11.5px] tracking-[0.04em] uppercase text-brand-muted font-semibold pb-2.5 pr-2.5 cursor-pointer select-none whitespace-nowrap hover:text-brand-900"
                      >
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleSort(col.key);
                          }}
                          className="inline-flex items-center gap-1 font-semibold uppercase focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 rounded"
                        >
                          <span>{col.label}</span>
                          <span className="opacity-60">{arrow}</span>
                        </button>
                      </th>
                    );
                  })}
                  <th className="text-left text-[11.5px] tracking-[0.04em] uppercase text-brand-muted font-semibold pb-2.5 pr-2.5 whitespace-nowrap">
                    {t.colStatus}
                  </th>
                </tr>
              </thead>
              <tbody>
                {documents.map((doc) => {
                  const badge = getUploaderBadgeInfo(doc.badge_status, t);
                  return (
                    <tr
                      key={doc.id}
                      onClick={() => setSelectedDocId(doc.id)}
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelectedDocId(doc.id);
                        }
                      }}
                      className="cursor-pointer hover:bg-[#F8FAEF] focus-visible:outline-none focus-visible:bg-[#F8FAEF]"
                    >
                      <td className="py-[13px] pr-2.5 border-t border-brand-border text-[13px] align-middle">
                        <div className="font-medium text-brand-900 break-all">
                          {doc.original_filename}
                        </div>
                        <div className="text-xs text-brand-muted mt-0.5 flex items-center gap-1.5 flex-wrap">
                          <span>{getDocumentTypeDisplay(doc.document_type, t, language, documentTypes)}</span>
                          <span aria-hidden="true">·</span>
                          <span className="font-mono">{doc.id.slice(0, 8)}</span>
                        </div>
                      </td>
                      <td className="py-[13px] pr-2.5 border-t border-brand-border text-[13px] text-brand-900 align-middle whitespace-nowrap">
                        {formatDateIST(doc.uploaded_at, language, true)}
                      </td>
                      <td className="py-[13px] pr-2.5 border-t border-brand-border text-[13px] text-brand-900 align-middle whitespace-nowrap">
                        {doc.verified_at
                          ? formatDateIST(doc.verified_at, language, true)
                          : "—"}
                      </td>
                      <td className="py-[13px] pr-2.5 border-t border-brand-border text-[13px] text-brand-900 align-middle whitespace-nowrap">
                        {formatFileSize(doc.file_size)}
                      </td>
                      <td className="py-[13px] pr-2.5 border-t border-brand-border text-[13px] align-middle">
                        <span
                          className={`inline-block px-2.5 py-[3px] rounded-[4px] text-xs font-semibold whitespace-nowrap ${badge.className}`}
                        >
                          {badge.label}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        <div className="flex flex-wrap justify-between items-center gap-2 mt-3.5 text-brand-muted text-[13px]">
          <span>
            {totalDocs > 0
              ? t.showingRange
                  .replace("{from}", String(startIdx))
                  .replace("{to}", String(endIdx))
                  .replace("{total}", String(totalDocs))
              : ""}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="border border-brand-border bg-white rounded-[6px] px-3 py-1.5 text-[13px] text-brand-900 disabled:opacity-40 disabled:cursor-default hover:border-brand-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              {t.prevButton}
            </button>
            <button
              type="button"
              disabled={page >= totalPages || loading}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="border border-brand-border bg-white rounded-[6px] px-3 py-1.5 text-[13px] text-brand-900 disabled:opacity-40 disabled:cursor-default hover:border-brand-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
            >
              {t.nextButton}
            </button>
          </div>
        </div>
      </section>

      <DocumentDetailDrawer
        documentId={selectedDocId}
        onClose={() => setSelectedDocId(null)}
        showFailureActions={false}
        documentTypes={documentTypes}
      />
    </div>
  );
};
