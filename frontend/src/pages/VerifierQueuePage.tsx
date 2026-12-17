import React, { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { API_BASE, useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import {
  type DocumentTypeOption,
  formatDateIST,
  getDocumentTypeDisplay,
} from "../utils/uploaderHelpers";
import {
  claimAndOpenDocument,
  getFieldsToCheckBadge,
  type VerifierQueueItem,
} from "../utils/verifierHelpers";
import { RefreshCw, Search } from "lucide-react";

type ClaimGroup = "all" | "mine" | "available";
type SortCol = "uploaded_at" | "filename" | "fields_to_check" | "confidence";

export const VerifierQueuePage: React.FC = () => {
  const { token } = useAuth();
  const { language, t } = useLanguage();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const initialClaim = (searchParams.get("claim") || "all") as ClaimGroup;
  const initialSort = (searchParams.get("sort") || "uploaded_at") as SortCol;

  const [documentTypes, setDocumentTypes] = useState<DocumentTypeOption[]>([]);
  const [items, setItems] = useState<VerifierQueueItem[]>([]);
  const [total, setTotal] = useState(0);
  const [uploaderOptions, setUploaderOptions] = useState<string[]>([]);
  const [page, setPage] = useState(1);
  const pageSize = 20;

  const [searchText, setSearchText] = useState("");
  const [docTypeFilter, setDocTypeFilter] = useState("all");
  const [uploaderFilter, setUploaderFilter] = useState("all");
  const [claimGroup, setClaimGroup] = useState<ClaimGroup>(
    initialClaim === "mine" || initialClaim === "available" ? initialClaim : "all"
  );
  const [sortBy, setSortBy] = useState<SortCol>(
    initialSort === "fields_to_check" ? "fields_to_check" : "uploaded_at"
  );
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [claimBanner, setClaimBanner] = useState<string | null>(null);
  const [claimingId, setClaimingId] = useState<string | null>(null);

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

  const fetchQueue = useCallback(async () => {
    if (!token) return;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
        claim_group: claimGroup,
        sort_by: sortBy,
        sort_dir: sortDir,
      });
      if (searchText.trim()) params.set("q", searchText.trim());
      if (docTypeFilter !== "all") params.set("document_type", docTypeFilter);
      if (uploaderFilter !== "all") params.set("uploaded_by", uploaderFilter);

      const res = await fetch(`${API_BASE}/verification/queue?${params.toString()}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new Error(t.errQueueLoad);
      }
      const data = await res.json();
      setItems(data.items || []);
      setTotal(data.total || 0);
      setUploaderOptions(data.uploader_options || []);
    } catch {
      setErrorMsg(t.errQueueLoad);
    } finally {
      setIsLoading(false);
    }
  }, [
    token,
    page,
    claimGroup,
    sortBy,
    sortDir,
    searchText,
    docTypeFilter,
    uploaderFilter,
    t.errQueueLoad,
  ]);

  useEffect(() => {
    fetchQueue();
  }, [fetchQueue]);

  const handleSort = (col: SortCol) => {
    setPage(1);
    if (sortBy === col) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(col);
      setSortDir(col === "filename" ? "asc" : "desc");
    }
  };

  const handleOpenDocument = async (docId: string) => {
    if (!token || claimingId) return;
    setClaimBanner(null);
    setClaimingId(docId);
    try {
      const res = await claimAndOpenDocument(token, docId);
      if (res.ok) {
        navigate(`/verifier/workspace/${docId}`);
        return;
      }
      if (res.conflict) {
        setClaimBanner(t.errClaimConflict);
        await fetchQueue();
      } else {
        setClaimBanner(t.errClaimFailed);
      }
    } finally {
      setClaimingId(null);
    }
  };

  const resetFilters = () => {
    setSearchText("");
    setDocTypeFilter("all");
    setUploaderFilter("all");
    setClaimGroup("all");
    setPage(1);
  };

  const hasFilters =
    searchText.trim() !== "" ||
    docTypeFilter !== "all" ||
    uploaderFilter !== "all" ||
    claimGroup !== "all";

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
            {t.verifierQueueTitle}
          </h1>
          <p className="mt-1 text-sm text-brand-muted">{t.verifierQueueLead}</p>
        </div>
        <button
          type="button"
          onClick={fetchQueue}
          disabled={isLoading}
          className="inline-flex items-center gap-1.5 border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-3.5 py-2 text-[13px] font-medium text-brand-900 transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          <span>{t.refreshButton}</span>
        </button>
      </div>

      {claimBanner && (
        <div
          role="status"
          className="mt-4 rounded-[8px] border border-[#E7B0A9] bg-[#FBE4E1] px-4 py-3 text-[13px] font-medium text-[#8E1B10]"
        >
          {claimBanner}
        </div>
      )}

      <div className="mt-5 bg-white border border-brand-border rounded-[10px] overflow-hidden">
        {/* Filter bar */}
        <div className="px-5 py-4 border-b border-brand-border flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-brand-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchText}
              onChange={(e) => {
                setSearchText(e.target.value);
                setPage(1);
              }}
              placeholder={t.verifierSearchPlaceholder}
              className="w-full h-[38px] pl-9 pr-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20"
            />
          </div>

          <select
            value={docTypeFilter}
            onChange={(e) => {
              setDocTypeFilter(e.target.value);
              setPage(1);
            }}
            aria-label={t.filterDocTypeLabel}
            className="h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
          >
            <option value="all">{t.filterAllTypes}</option>
            {documentTypes.map((dt) => (
              <option key={dt.id} value={dt.id}>
                {language === "ka" ? dt.label_ka : dt.label_en}
              </option>
            ))}
          </select>

          <select
            value={uploaderFilter}
            onChange={(e) => {
              setUploaderFilter(e.target.value);
              setPage(1);
            }}
            aria-label={t.colUploadedBy}
            className="h-[38px] px-3 border border-brand-border rounded-[6px] bg-white text-[13px] text-brand-900 focus:outline-none focus:border-brand-500"
          >
            <option value="all">{t.filterAllUploaders}</option>
            {uploaderOptions.map((empId) => (
              <option key={empId} value={empId}>
                {empId}
              </option>
            ))}
          </select>

          <div className="flex flex-wrap gap-1.5">
            {(
              [
                { key: "all", label: t.chipAll },
                { key: "mine", label: t.chipClaimedByMe },
                { key: "available", label: t.chipAvailable },
              ] as const
            ).map((chip) => {
              const active = claimGroup === chip.key;
              return (
                <button
                  key={chip.key}
                  type="button"
                  onClick={() => {
                    setClaimGroup(chip.key);
                    setPage(1);
                  }}
                  className={`rounded-full px-3.5 py-1.5 text-xs font-medium border transition-colors ${
                    active
                      ? "bg-brand-900 border-brand-900 text-white"
                      : "bg-white border-brand-border text-brand-900 hover:border-brand-500"
                  }`}
                >
                  {chip.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Content */}
        {errorMsg ? (
          <div className="p-8 text-center">
            <p className="text-sm text-[#8E1B10] font-medium">{errorMsg}</p>
            <button
              type="button"
              onClick={fetchQueue}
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
                  <th className="py-3 px-4 whitespace-nowrap">{t.colUploadedBy}</th>
                  <th className="py-3 px-4 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => handleSort("fields_to_check")}
                      className="inline-flex items-center gap-1 hover:text-brand-900"
                    >
                      <span>{t.colFieldsToCheck}</span>
                      {sortBy === "fields_to_check" && <span>{sortDir === "asc" ? "↑" : "↓"}</span>}
                    </button>
                  </th>
                  <th className="py-3 px-4 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => handleSort("confidence")}
                      className="inline-flex items-center gap-1 hover:text-brand-900"
                    >
                      <span>{t.colReadQuality}</span>
                      {sortBy === "confidence" && <span>{sortDir === "asc" ? "↑" : "↓"}</span>}
                    </button>
                  </th>
                  <th className="py-3 px-4 whitespace-nowrap">{t.colQueueStatus}</th>
                  <th className="py-3 px-4 text-right" />
                </tr>
              </thead>
              <tbody>
                {isLoading ? (
                  Array.from({ length: 5 }).map((_, idx) => (
                    <tr key={idx} className="border-b border-brand-border/70 animate-pulse">
                      <td className="py-4 px-4" colSpan={7}>
                        <div className="h-4 bg-[#EEF2DD] rounded w-3/4" />
                      </td>
                    </tr>
                  ))
                ) : items.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-12 px-6 text-center text-sm text-brand-muted">
                      <p>{hasFilters ? t.emptyQueueFilter : t.emptyQueueAll}</p>
                      {hasFilters && (
                        <button
                          type="button"
                          onClick={resetFilters}
                          className="mt-3 px-3.5 py-1.5 rounded-[6px] border border-brand-border text-xs font-medium text-brand-900 hover:border-brand-500"
                        >
                          {t.resetFiltersButton}
                        </button>
                      )}
                    </td>
                  </tr>
                ) : (
                  items.map((item) => {
                    const checkBadge = getFieldsToCheckBadge(item.fields_to_check, t);
                    const typeLabel = getDocumentTypeDisplay(
                      item.document_type,
                      t,
                      language,
                      documentTypes
                    );
                    return (
                      <tr
                        key={item.id}
                        onClick={() => handleOpenDocument(item.id)}
                        className="border-b border-[#EDF1E4] last:border-b-0 hover:bg-[#FAFDF4] cursor-pointer transition-colors"
                      >
                        <td className="py-3.5 px-4">
                          <div className="text-sm font-medium text-brand-900 break-all">
                            {item.original_filename}
                          </div>
                          <div className="mt-1 flex items-center gap-1.5 text-xs text-brand-muted font-mono">
                            <span className="inline-block px-1.5 py-0.5 rounded-[4px] bg-[#EEF2DD] text-[#2E4A27] font-sans text-[11px] font-medium">
                              {typeLabel}
                            </span>
                            <span title={item.id}>{item.id.slice(0, 8)}</span>
                          </div>
                        </td>
                        <td className="py-3.5 px-4 text-[13px] text-brand-muted whitespace-nowrap">
                          {formatDateIST(item.uploaded_at, language, true)}
                        </td>
                        <td className="py-3.5 px-4 text-[13px] text-brand-900 whitespace-nowrap">
                          <div className="font-medium">{item.uploader_name || item.uploaded_by_employee_id || "—"}</div>
                          {item.uploader_name && item.uploaded_by_employee_id && (
                            <div className="text-[11px] text-brand-muted font-mono">
                              {item.uploaded_by_employee_id}
                            </div>
                          )}
                        </td>
                        <td className="py-3.5 px-4 whitespace-nowrap">
                          <span
                            className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${checkBadge.className}`}
                          >
                            {checkBadge.label}
                          </span>
                        </td>
                        <td className="py-3.5 px-4 text-[13px] font-medium text-brand-900 tabular-nums whitespace-nowrap">
                          {item.overall_confidence !== null &&
                          item.overall_confidence !== undefined
                            ? `${(item.overall_confidence * 100).toFixed(1)}%`
                            : "—"}
                        </td>
                        <td className="py-3.5 px-4 whitespace-nowrap">
                          <span
                            className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${
                              item.claimed_by_me
                                ? "bg-[#EDE6F7] text-[#4B2E83]"
                                : "bg-[#EEF2DD] text-[#2E4A27]"
                            }`}
                          >
                            {item.claimed_by_me ? t.statusClaimedByYou : t.statusAvailable}
                          </span>
                        </td>
                        <td className="py-3.5 px-4 text-right whitespace-nowrap">
                          <button
                            type="button"
                            disabled={claimingId === item.id}
                            onClick={(e) => {
                              e.stopPropagation();
                              handleOpenDocument(item.id);
                            }}
                            className="bg-brand-700 hover:bg-brand-900 text-white rounded-[6px] px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-60"
                          >
                            {item.claimed_by_me ? t.btnContinueReview : t.btnStartReview}
                          </button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* Footer */}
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
