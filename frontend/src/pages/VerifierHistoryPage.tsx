import React, { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { API_BASE, useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import {
  type DocumentTypeOption,
  formatDateIST,
  getDocumentTypeDisplay,
} from "../utils/uploaderHelpers";
import { type VerifierHistoryItem } from "../utils/verifierHelpers";

type SortCol = "completed_at" | "uploaded_at" | "filename";

export const VerifierHistoryPage: React.FC = () => {
  const { token } = useAuth();
  const { language, t } = useLanguage();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const initialStatus = searchParams.get("status") || "all";

  const [documentTypes, setDocumentTypes] = useState<DocumentTypeOption[]>([]);
  const [items, setItems] = useState<VerifierHistoryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [uploaderOptions, setUploaderOptions] = useState<string[]>([]);
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [searchText, setSearchText] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [statusFilter, setStatusFilter] = useState(
    initialStatus === "verified" ||
      initialStatus === "sent_back" ||
      initialStatus === "rejected" ||
      initialStatus === "pending"
      ? initialStatus
      : "all"
  );
  const [uploaderFilter, setUploaderFilter] = useState("all");
  const [sortBy, setSortBy] = useState<SortCol>("completed_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    fetch(`${API_BASE}/documents/config`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data?.document_types) {
          setDocumentTypes(data.document_types);
        }
      })
      .catch(() => {});
  }, [token]);

  const fetchHistory = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
        scope: "all",
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      if (searchText.trim()) params.set("q", searchText.trim());
      if (dateFrom) params.set("date_from", dateFrom);
      if (dateTo) params.set("date_to", dateTo);
      if (statusFilter !== "all") params.set("status", statusFilter);
      if (uploaderFilter !== "all") params.set("uploaded_by", uploaderFilter);

      const res = await fetch(`${API_BASE}/analytics/verifier/history?${params.toString()}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new Error(t.errHistoryLoad);
      }
      const data = await res.json();
      setItems(data.items || []);
      setTotal(data.total || 0);
      setUploaderOptions(data.uploader_options || []);
    } catch {
      setErrorMsg(t.errHistoryLoad);
    } finally {
      setIsLoading(false);
    }
  }, [
    token,
    page,
    sortBy,
    sortDir,
    searchText,
    dateFrom,
    dateTo,
    statusFilter,
    uploaderFilter,
    t.errHistoryLoad,
  ]);

  useEffect(() => {
    fetchHistory();
  }, [fetchHistory]);

  const handleSort = (col: SortCol) => {
    setPage(1);
    if (sortBy === col) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(col);
      setSortDir(col === "filename" ? "asc" : "desc");
    }
  };

  const resetFilters = () => {
    setSearchText("");
    setDateFrom("");
    setDateTo("");
    setStatusFilter("all");
    setUploaderFilter("all");
    setPage(1);
  };

  const hasFilters =
    searchText.trim() !== "" ||
    dateFrom !== "" ||
    dateTo !== "" ||
    statusFilter !== "all" ||
    uploaderFilter !== "all";

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const fromIdx = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const toIdx = Math.min(total, page * pageSize);

  const countLabel = (total === 1 ? t.countVerifierDocSingular : t.countVerifierDocPlural).replace(
    "{n}",
    String(total)
  );

  return (
    <div className="max-w-[1200px] mx-auto px-4 sm:px-8 pt-7 pb-14">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[24px] font-semibold tracking-[-0.015em] text-brand-900">
            {t.historyPageTitle}
          </h1>
          <p className="mt-1 text-sm text-brand-muted">{t.verifierHistoryLead}</p>
        </div>
        <span className="inline-flex items-center px-3 py-1 rounded-full bg-white border border-brand-border text-xs font-medium text-brand-900">
          {countLabel}
        </span>
      </div>

      {/* Filters bar */}
      <div className="mt-5 bg-white border border-brand-border rounded-[10px] p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-[1.5fr_1fr_1fr_1fr_1fr_auto] gap-3 items-end">
        <div>
          <label className="block text-xs font-medium text-brand-muted mb-1.5">
            {t.filterSearchLabel}
          </label>
          <input
            type="text"
            value={searchText}
            onChange={(e) => {
              setSearchText(e.target.value);
              setPage(1);
            }}
            placeholder={t.filterSearchPlaceholder}
            className="w-full h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-brand-muted mb-1.5">
            {t.filterFromLabel}
          </label>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
            className="w-full h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-brand-muted mb-1.5">
            {t.filterToLabel}
          </label>
          <input
            type="date"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.target.value);
              setPage(1);
            }}
            className="w-full h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-brand-muted mb-1.5">
            {t.colStatus}
          </label>
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="w-full h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
          >
            <option value="all">{t.filterAllStatusesShort}</option>
            <option value="pending">{t.adminStatusPending}</option>
            <option value="verified">{t.chipVerified}</option>
            <option value="sent_back">{t.statusSentBack}</option>
            <option value="rejected">{t.adminStatusRejected}</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-brand-muted mb-1.5">
            {t.colUploadedBy}
          </label>
          <select
            value={uploaderFilter}
            onChange={(e) => {
              setUploaderFilter(e.target.value);
              setPage(1);
            }}
            className="w-full h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
          >
            <option value="all">{t.filterAllUploaders}</option>
            {uploaderOptions.map((empId) => (
              <option key={empId} value={empId}>
                {empId}
              </option>
            ))}
          </select>
        </div>

        <button
          type="button"
          onClick={resetFilters}
          className="h-[38px] px-4 rounded-[6px] border border-brand-border bg-white hover:border-brand-500 text-[13px] font-medium text-brand-900 transition-colors"
        >
          {t.resetFiltersButton}
        </button>
      </div>

      {/* Table Card */}
      <div className="mt-4 bg-white border border-brand-border rounded-[10px] overflow-hidden">
        {errorMsg ? (
          <div className="p-8 text-center">
            <p className="text-sm text-[#8E1B10] font-medium">{errorMsg}</p>
            <button
              type="button"
              onClick={fetchHistory}
              className="mt-3 px-4 py-2 rounded-[6px] border border-brand-border text-xs font-medium text-brand-900 hover:border-brand-500"
            >
              {t.retryButton}
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-brand-border bg-[#F9FBF3] text-xs font-semibold text-brand-muted">
                  <th className="py-3 px-4 whitespace-nowrap">{t.drawerDocIdLabel}</th>
                  <th className="py-3 px-4">
                    <button
                      type="button"
                      onClick={() => handleSort("filename")}
                      className="inline-flex items-center gap-1 hover:text-brand-900"
                    >
                      <span>{t.colDocument}</span>
                      {sortBy === "filename" && <span>{sortDir === "asc" ? "↑" : "↓"}</span>}
                    </button>
                  </th>
                  <th className="py-3 px-4 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => handleSort("uploaded_at")}
                      className="inline-flex items-center gap-1 hover:text-brand-900"
                    >
                      <span>{t.colUploaded}</span>
                      {sortBy === "uploaded_at" && <span>{sortDir === "asc" ? "↑" : "↓"}</span>}
                    </button>
                  </th>
                  <th className="py-3 px-4 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => handleSort("completed_at")}
                      className="inline-flex items-center gap-1 hover:text-brand-900"
                    >
                      <span>{t.colCompleted}</span>
                      {sortBy === "completed_at" && <span>{sortDir === "asc" ? "↑" : "↓"}</span>}
                    </button>
                  </th>
                  <th className="py-3 px-4 whitespace-nowrap">{t.colStatus}</th>
                </tr>
              </thead>
              <tbody>
                {isLoading ? (
                  Array.from({ length: 5 }).map((_, idx) => (
                    <tr key={idx} className="border-b border-brand-border/70 animate-pulse">
                      <td className="py-4 px-4" colSpan={5}>
                        <div className="h-4 bg-[#EEF2DD] rounded w-3/4" />
                      </td>
                    </tr>
                  ))
                ) : items.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-12 px-6 text-center text-sm text-brand-muted">
                      {hasFilters ? t.emptyHistoryFiltered : t.emptyVerifierHistoryClean}
                    </td>
                  </tr>
                ) : (
                  items.map((item) => {
                    const typeLabel = getDocumentTypeDisplay(
                      item.document_type,
                      t,
                      language,
                      documentTypes
                    );
                    const isVerified = item.history_status === "verified";
                    const isRejected = item.history_status === "rejected";
                    const isPending = item.history_status === "pending";
                    return (
                      <tr
                        key={item.document_id}
                        onClick={() => navigate(`/verifier/workspace/${item.document_id}`)}
                        className="border-b border-[#EDF1E4] last:border-b-0 hover:bg-[#FAFDF4] cursor-pointer transition-colors"
                      >
                        <td
                          className="py-3.5 px-4 text-xs text-brand-muted font-mono whitespace-nowrap"
                          title={item.document_id}
                        >
                          {item.document_id.slice(0, 8)}
                        </td>
                        <td className="py-3.5 px-4">
                          <div className="text-sm font-medium text-brand-900 break-all">
                            {item.original_filename}
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-brand-muted">
                            <span className="inline-block px-1.5 py-0.5 rounded-[4px] bg-[#EEF2DD] text-[#2E4A27] text-[11px] font-medium">
                              {typeLabel}
                            </span>
                            {(item.uploader_name || item.uploader_employee_id) && (
                              <span>
                                {item.uploader_name || item.uploader_employee_id}
                                {item.uploader_name && item.uploader_employee_id && (
                                  <span className="font-mono"> ({item.uploader_employee_id})</span>
                                )}
                              </span>
                            )}
                            {item.verifier_employee_id && (
                              <span className="font-mono text-[11px]">
                                · {item.verifier_name ? `${item.verifier_name} (${item.verifier_employee_id})` : item.verifier_employee_id}
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="py-3.5 px-4 text-[13px] text-brand-muted whitespace-nowrap">
                          {formatDateIST(item.upload_date, language, true)}
                        </td>
                        <td className="py-3.5 px-4 text-[13px] text-brand-muted whitespace-nowrap">
                          {item.completed_date
                            ? formatDateIST(item.completed_date, language, true)
                            : "—"}
                        </td>
                        <td className="py-3.5 px-4 whitespace-nowrap">
                          <span
                            className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${
                              isVerified
                                ? "bg-[#E3F1D6] text-[#1E5410]"
                                : isRejected
                                  ? "bg-[#FBE4E1] text-[#8E1B10]"
                                  : isPending
                                    ? "bg-[#EEF2DD] text-[#2E4A27]"
                                    : "bg-[#FFF3CD] text-[#7A5200]"
                            }`}
                          >
                            {isVerified
                              ? t.badgeVERIFIED
                              : isRejected
                                ? t.adminStatusRejected
                                : isPending
                                  ? t.adminStatusPending
                                  : t.statusSentBack}
                          </span>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}

        <div className="px-5 py-3 border-t border-brand-border flex flex-wrap items-center justify-between gap-3 text-[13px] text-brand-muted">
          <span>
            {total > pageSize
              ? t.showingRange
                  .replace("{from}", String(fromIdx))
                  .replace("{to}", String(toIdx))
                  .replace("{total}", String(total))
              : countLabel}
          </span>
          {total > pageSize && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-3 py-1.5 rounded-[6px] border border-brand-border bg-white text-brand-900 disabled:opacity-40"
              >
                {t.prevButton}
              </button>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="px-3 py-1.5 rounded-[6px] border border-brand-border bg-white text-brand-900 disabled:opacity-40"
              >
                {t.nextButton}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
