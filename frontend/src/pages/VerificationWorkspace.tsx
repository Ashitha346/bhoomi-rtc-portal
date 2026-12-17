import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { API_BASE, useAuth } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import { CadastralMapViewer, type CadastralMapData, type CadastralParcelItem } from "../components/CadastralMapViewer";
import {
  type DocumentTypeOption,
  formatDateIST,
  getDocumentTypeDisplay,
} from "../utils/uploaderHelpers";
import {
  ArrowLeft,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  GitCompare,
  Lock,
  Plus,
  RotateCw,
  ZoomIn,
  ZoomOut,
} from "lucide-react";

interface DocumentFieldDetail {
  id: string;
  field_key: string;
  extracted_value: string | null;
  normalized_value: string | null;
  corrected_value: string | null;
  not_on_document?: boolean;
  ocr_confidence: number;
  validation_confidence: number;
  requires_human_review: boolean;
  bbox: any;
  page_number: number;
}

interface Landowner {
  id?: string;
  owner_name: string;
  extent_acres?: number | null;
  extent_guntas?: number | null;
  sequence_no: number;
}

interface Crop {
  id?: string;
  crop_name: string;
  cultivated_acres?: number | null;
  cultivated_guntas?: number | null;
  season?: string | null;
}

interface WorkspaceData {
  document_id: string;
  original_filename: string;
  document_type: string;
  mime_type: string;
  file_size: number;
  uploaded_at: string;
  uploader_name?: string | null;
  uploaded_by_employee_id?: string | null;
  claimed_at: string | null;
  assigned_verifier_id: string | null;
  assigned_verifier_name: string | null;
  assigned_verifier_employee_id?: string | null;
  verified_at?: string | null;
  verifier_name?: string | null;
  verifier_employee_id?: string | null;
  processing_status: string;
  verification_status: string;
  page_count: number;
  fields: DocumentFieldDetail[];
  landowners: Landowner[];
  crops: Crop[];
  cadastral_map?: CadastralMapData | null;
  agreement_of_sale?: {
    id: string;
    document_id: string;
    overall_confidence: number | null;
    is_verified: boolean;
    matched_rtc_record_id: string | null;
    matched_cadastral_parcel_id: string | null;
    matched_landowner_id: string | null;
    match_notes: string | null;
  } | null;
  verification_history: Array<{
    id: string;
    field_key: string | null;
    action: string;
    remarks: string | null;
    created_at: string;
  }>;
}

interface FieldInputState {
  value: string;
  confirmed: boolean;
  notOnDoc: boolean;
}

const RTC_FIELD_ORDER = [
  "survey_hissa",
  "landowners",
  "land_extent",
  "location",
  "mutation_number",
  "crops",
] as const;

const CADASTRAL_FIELD_ORDER = [
  "cadastral_location",
  "survey_numbers",
  "boundaries_geometry",
  "map_extent_area",
  "geo_features",
  "orientation_scale",
] as const;

const AGREEMENT_SECTIONS = [
  {
    id: "estamp",
    title: "e-Stamp Details",
    items: [
      { key: "certificate_number", label: "Certificate Number", placeholder: "e.g. IN-KA300478108434791" },
      { key: "certificate_issue_date", label: "Certificate Issued Date", placeholder: "e.g. 10-Nov-2010 10:50 AM" },
      { key: "account_reference", label: "Account Reference", placeholder: "e.g. NONACC (FI)/..." },
      { key: "unique_document_reference", label: "Unique Document Reference", placeholder: "e.g. SUBIN-KA..." },
      { key: "purchased_by", label: "Purchased By", placeholder: "Purchaser of e-Stamp" },
      { key: "description_of_document", label: "Description of Document", placeholder: "e.g. Article 12 Bond" },
      { key: "description", label: "Description", placeholder: "e.g. AGREEMENT" },
      { key: "consideration_price", label: "Consideration Price (Rs.)", placeholder: "e.g. Rs. 0 (Zero)" },
      { key: "seller_name", label: "Seller", placeholder: "Mapped from First Party" },
      { key: "buyer_name", label: "Buyer", placeholder: "Mapped from Second Party" },
      { key: "stamp_duty_paid_by", label: "Stamp Duty Paid By", placeholder: "Name of stamp duty payer" },
      { key: "stamp_duty_amount", label: "Stamp Duty Amount (Rs.)", placeholder: "e.g. Rs. 200 (Two Hundred only)" },
    ],
  },
  {
    id: "agreement",
    title: "Agreement Details",
    items: [
      { key: "agreement_type", label: "Agreement Type", placeholder: "e.g. Agreement of Sale" },
      { key: "agreement_date", label: "Agreement Date", placeholder: "e.g. 16 November 2010" },
    ],
  },
];

function parseLocationParts(raw: string): [string, string, string] {
  if (!raw.trim()) return ["", "", ""];
  const parts = raw.split(/[,;\n]+/).map((p) => p.trim());
  return [parts[0] || "", parts[1] || "", parts[2] || ""];
}

function normalizeBboxPercent(
  bbox: any,
  natW: number,
  natH: number
): { left: number; top: number; width: number; height: number } | null {
  if (!bbox) return null;
  let x1 = 0;
  let y1 = 0;
  let x2 = 0;
  let y2 = 0;
  if (Array.isArray(bbox) && bbox.length >= 4 && Array.isArray(bbox[0])) {
    const xs = bbox.map((pt: number[]) => pt[0]);
    const ys = bbox.map((pt: number[]) => pt[1]);
    x1 = Math.min(...xs);
    x2 = Math.max(...xs);
    y1 = Math.min(...ys);
    y2 = Math.max(...ys);
  } else if (Array.isArray(bbox) && bbox.length === 4 && typeof bbox[0] === "number") {
    [x1, y1, x2, y2] = bbox;
  } else {
    return null;
  }
  if (x2 <= 1 && y2 <= 1) {
    return {
      left: Math.max(0, x1 * 100),
      top: Math.max(0, y1 * 100),
      width: Math.max(1, (x2 - x1) * 100),
      height: Math.max(1, (y2 - y1) * 100),
    };
  }
  const refW = natW > 0 ? natW : 1200;
  const refH = natH > 0 ? natH : 800;
  return {
    left: Math.max(0, Math.min(98, (x1 / refW) * 100)),
    top: Math.max(0, Math.min(98, (y1 / refH) * 100)),
    width: Math.max(2, Math.min(100, ((x2 - x1) / refW) * 100)),
    height: Math.max(1.5, Math.min(100, ((y2 - y1) / refH) * 100)),
  };
}

function formatFriendlyWorkspaceStatus(
  procStatus: string,
  t: typeof import("../i18n/translations").translations.en
): { label: string; className: string } {
  switch (procStatus) {
    case "VERIFIED":
      return { label: t.badgeVERIFIED, className: "bg-[#E3F1D6] text-[#1E5410]" };
    case "UNDER_VERIFICATION":
      return { label: t.statusReviewedBadge, className: "bg-[#EDE6F7] text-[#4B2E83]" };
    case "REUPLOAD_REQUIRED":
      return { label: t.statusSentBack, className: "bg-[#FFF3CD] text-[#7A5200]" };
    default:
      return { label: t.statusAwaitingBadge, className: "bg-[#EEF2DD] text-[#2E4A27]" };
  }
}

export const VerificationWorkspace: React.FC = () => {
  const { documentId } = useParams<{ documentId: string }>();
  const { employee, token } = useAuth();
  const { language, t, toggleLanguage } = useLanguage();
  const navigate = useNavigate();

  const [documentTypes, setDocumentTypes] = useState<DocumentTypeOption[]>([]);
  const [workspace, setWorkspace] = useState<WorkspaceData | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Viewer state
  const [currentPage, setCurrentPage] = useState(1);
  const [zoom, setZoom] = useState(1);
  const [rot, setRot] = useState(0);
  const [imgSize, setImgSize] = useState({ width: 842, height: 595 });
  const [pageImageUrl, setPageImageUrl] = useState<string | null>(null);
  const [imageLoading, setImageLoading] = useState(false);
  const [imageError, setImageError] = useState<string | null>(null);
  const [leftPct, setLeftPct] = useState(50);
  const viewerScrollRef = useRef<HTMLDivElement | null>(null);
  const stageContainerRef = useRef<HTMLDivElement | null>(null);
  const [viewerWidthPx, setViewerWidthPx] = useState(560);
  const splitContainerRef = useRef<HTMLDivElement | null>(null);
  const cardRefs = useRef<Record<string, HTMLDivElement | null>>({});

  // Field form states
  const [formFields, setFormFields] = useState<Record<string, FieldInputState>>({});
  const [landownersList, setLandownersList] = useState<Landowner[]>([{ owner_name: "", sequence_no: 1 }]);
  const [cropsList, setCropsList] = useState<Crop[]>([{ crop_name: "" }]);
  const [locationParts, setLocationParts] = useState<[string, string, string]>(["", "", ""]);
  const [focusedFieldKey, setFocusedFieldKey] = useState<string>("survey_hissa");
  const [onlyFlagged, setOnlyFlagged] = useState(false);

  // Cadastral map state
  const [cadastralMeta, setCadastralMeta] = useState({
    district: "",
    taluk: "",
    hobli: "",
    village: "",
    scale_text: "",
    north_arrow_detected: false,
  });
  const [parcelsList, setParcelsList] = useState<CadastralParcelItem[]>([]);
  const [selectedParcelIndex, setSelectedParcelIndex] = useState<number | null>(null);
  const [rtcCandidates, setRtcCandidates] = useState<Array<any>>([]);
  const [selectedRtcId, setSelectedRtcId] = useState("");
  const [comparisonResult, setComparisonResult] = useState<any>(null);
  const [isComparing, setIsComparing] = useState(false);

  // Menus, modals, dirty state, toast
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [sendMenuOpen, setSendMenuOpen] = useState(false);
  const [sendModalMode, setSendModalMode] = useState<"return" | "clearer" | null>(null);
  const [modalRemarks, setModalRemarks] = useState("");
  const [modalReason, setModalReason] = useState<string>("Blurry or unreadable");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isDirty, setIsDirty] = useState(false);
  const [lastSavedTime, setLastSavedTime] = useState<string | null>(null);
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToastMsg(msg);
    window.setTimeout(() => {
      setToastMsg((prev) => (prev === msg ? null : prev));
    }, 2200);
  }, []);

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

  useEffect(() => {
    const closeMenus = () => {
      setDetailsOpen(false);
      setSendMenuOpen(false);
    };
    window.addEventListener("click", closeMenus);
    return () => window.removeEventListener("click", closeMenus);
  }, []);

  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (isDirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [isDirty]);

  useEffect(() => {
    const updateSize = () => {
      if (viewerScrollRef.current) {
        setViewerWidthPx(Math.max(280, viewerScrollRef.current.clientWidth - 32));
      }
    };
    updateSize();
    window.addEventListener("resize", updateSize);
    return () => window.removeEventListener("resize", updateSize);
  }, [leftPct]);

  const fetchWorkspace = useCallback(async () => {
    if (!token || !documentId) return;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE}/verification/documents/${documentId}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new Error("Could not load verification workspace.");
      }
      const data: WorkspaceData = await res.json();
      setWorkspace(data);

      const isCadastral = data.document_type === "CADASTRAL_MAP";
      const isAgreement = data.document_type === "AGREEMENT_OF_SALE";
      const initFields: Record<string, FieldInputState> = {};

      if (isCadastral) {
        CADASTRAL_FIELD_ORDER.forEach((k) => {
          initFields[k] = { value: "", confirmed: false, notOnDoc: false };
        });
      } else if (isAgreement) {
        AGREEMENT_SECTIONS.forEach((sec) => {
          sec.items.forEach((it) => {
            initFields[it.key] = { value: "", confirmed: false, notOnDoc: false };
          });
        });
      } else {
        RTC_FIELD_ORDER.forEach((k) => {
          initFields[k] = { value: "", confirmed: false, notOnDoc: false };
        });
      }

      const alreadyVerified = data.processing_status === "VERIFIED";
      data.fields.forEach((f) => {
        const isNotOnDoc = Boolean(f.not_on_document);
        const val = isNotOnDoc
          ? ""
          : f.corrected_value !== null && f.corrected_value !== undefined
          ? f.corrected_value
          : f.normalized_value || f.extracted_value || "";
        const wasSavedReviewed =
          isNotOnDoc ||
          (alreadyVerified && !f.requires_human_review) ||
          (f.corrected_value !== null && !f.requires_human_review);
        initFields[f.field_key] = {
          value: val,
          confirmed: wasSavedReviewed,
          notOnDoc: isNotOnDoc,
        };
      });

      setFormFields(initFields);

      if (!isCadastral && !isAgreement) {
        if (initFields.landowners?.notOnDoc) {
          setLandownersList([{ owner_name: "", sequence_no: 1 }]);
        } else if (data.landowners.length > 0) {
          setLandownersList(data.landowners);
        } else if (initFields.landowners?.value) {
          const splitOwners = initFields.landowners.value
            .split(/[;\n]+/)
            .map((s) => s.trim())
            .filter(Boolean);
          setLandownersList(
            splitOwners.length > 0
              ? splitOwners.map((name, i) => ({ owner_name: name, sequence_no: i + 1 }))
              : [{ owner_name: "", sequence_no: 1 }]
          );
        } else {
          setLandownersList([{ owner_name: "", sequence_no: 1 }]);
        }

        if (initFields.location?.notOnDoc) {
          setLocationParts(["", "", ""]);
        } else {
          setLocationParts(parseLocationParts(initFields.location?.value || ""));
        }

        if (initFields.crops?.notOnDoc) {
          setCropsList([{ crop_name: "" }]);
        } else if (data.crops.length > 0) {
          setCropsList(data.crops);
        } else if (initFields.crops?.value) {
          setCropsList([{ crop_name: initFields.crops.value }]);
        } else {
          setCropsList([{ crop_name: "" }]);
        }
      }

      if (isCadastral && data.cadastral_map) {
        const cm = data.cadastral_map;
        setCadastralMeta({
          district: cm.district || "",
          taluk: cm.taluk || "",
          hobli: cm.hobli || "",
          village: cm.village || "",
          scale_text: cm.scale_text || "",
          north_arrow_detected: Boolean(cm.north_arrow_detected),
        });
        setParcelsList(cm.parcels || []);
        setSelectedParcelIndex(cm.parcels?.[0]?.parcel_index ?? null);

        fetch(`${API_BASE}/cadastral/documents/${data.document_id}/compare-rtc`, {
          headers: { Authorization: `Bearer ${token}` },
        })
          .then((r) => (r.ok ? r.json() : null))
          .then((cData) => {
            if (cData?.rtc_candidates) {
              setRtcCandidates(cData.rtc_candidates);
              if (cData.rtc_candidates.length > 0) {
                setSelectedRtcId((prev) => prev || cData.rtc_candidates[0].document_id);
              }
            }
          })
          .catch(() => {});
      }

      const firstKey = Object.keys(initFields)[0] || "survey_hissa";
      const firstFlagged = Object.keys(initFields).find((k) => {
        const fMeta = data.fields.find((df) => df.field_key === k);
        return (
          !initFields[k].confirmed &&
          fMeta &&
          (fMeta.ocr_confidence < 0.4 || fMeta.requires_human_review)
        );
      });
      setFocusedFieldKey(firstFlagged || firstKey);
      setIsDirty(false);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Error loading workspace");
    } finally {
      setIsLoading(false);
    }
  }, [documentId, token]);

  useEffect(() => {
    fetchWorkspace();
  }, [fetchWorkspace]);

  useEffect(() => {
    if (!token || !workspace?.document_id) return;
    let active = true;
    let objectUrl: string | null = null;
    const loadImg = async () => {
      setImageLoading(true);
      setImageError(null);
      try {
        const res = await fetch(
          `${API_BASE}/verification/documents/${workspace.document_id}/pages/${currentPage}/image`,
          { headers: { Authorization: `Bearer ${token}` } }
        );
        if (!res.ok) throw new Error("Failed to load document page image");
        const blob = await res.blob();
        if (active) {
          objectUrl = URL.createObjectURL(blob);
          setPageImageUrl(objectUrl);
        }
      } catch (err: unknown) {
        if (active) {
          setImageError(err instanceof Error ? err.message : "Error loading page");
        }
      } finally {
        if (active) setImageLoading(false);
      }
    };
    loadImg();
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [token, workspace?.document_id, currentPage]);

  const orderedKeys = useMemo(() => {
    if (!workspace) return [...RTC_FIELD_ORDER];
    if (workspace.document_type === "CADASTRAL_MAP") return [...CADASTRAL_FIELD_ORDER];
    if (workspace.document_type === "AGREEMENT_OF_SALE") {
      return AGREEMENT_SECTIONS.flatMap((s) => s.items.map((i) => i.key));
    }
    return [...RTC_FIELD_ORDER];
  }, [workspace]);

  const isFieldFlagged = useCallback(
    (key: string) => {
      const fMeta = workspace?.fields.find((f) => f.field_key === key);
      if (!fMeta) return false;
      return fMeta.ocr_confidence < 0.4 || Boolean(fMeta.requires_human_review);
    },
    [workspace]
  );

  const selectField = useCallback(
    (key: string, fromDoc = false) => {
      setFocusedFieldKey(key);
      const fMeta = workspace?.fields.find((f) => f.field_key === key);
      if (fMeta?.page_number && fMeta.page_number !== currentPage) {
        setCurrentPage(fMeta.page_number);
      }
      if (fromDoc) {
        const card = cardRefs.current[key];
        if (card) {
          card.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      } else if (fMeta?.bbox && viewerScrollRef.current && stageContainerRef.current) {
        const rect = normalizeBboxPercent(fMeta.bbox, imgSize.width, imgSize.height);
        if (rect) {
          const v = viewerScrollRef.current;
          const stageW = stageContainerRef.current.clientWidth;
          const stageH = stageContainerRef.current.clientHeight;
          const targetX = (rect.left / 100) * stageW - 80;
          const targetY = (rect.top / 100) * stageH - 80;
          v.scrollTo({
            left: Math.max(0, targetX),
            top: Math.max(0, targetY),
            behavior: "smooth",
          });
        }
      }
    },
    [workspace, currentPage, imgSize]
  );

  const advanceToNextUnreviewed = useCallback(
    (currentKey: string, updated: Record<string, FieldInputState>) => {
      const idx = orderedKeys.indexOf(currentKey);
      const nextKey = orderedKeys.find((k, j) => j > idx && !updated[k]?.confirmed);
      if (nextKey) {
        selectField(nextKey, false);
      }
    },
    [orderedKeys, selectField]
  );

  const updateFieldValue = (key: string, val: string) => {
    setIsDirty(true);
    setFormFields((prev) => ({
      ...prev,
      [key]: { ...prev[key], value: val, notOnDoc: false, confirmed: false },
    }));
  };

  const confirmField = (key: string) => {
    setIsDirty(true);
    setFormFields((prev) => {
      const next = {
        ...prev,
        [key]: { ...prev[key], confirmed: true, notOnDoc: false },
      };
      advanceToNextUnreviewed(key, next);
      return next;
    });
  };

  const markNotOnDocument = (key: string) => {
    setIsDirty(true);
    if (key === "landowners") setLandownersList([{ owner_name: "", sequence_no: 1 }]);
    if (key === "location") setLocationParts(["", "", ""]);
    if (key === "crops") setCropsList([{ crop_name: "" }]);
    setFormFields((prev) => {
      const next = {
        ...prev,
        [key]: { value: "", confirmed: true, notOnDoc: true },
      };
      advanceToNextUnreviewed(key, next);
      return next;
    });
  };

  const editField = (key: string) => {
    setFormFields((prev) => ({
      ...prev,
      [key]: { ...prev[key], confirmed: false },
    }));
    selectField(key, false);
  };

  const resetFieldToRead = (key: string) => {
    const fMeta = workspace?.fields.find((f) => f.field_key === key);
    const readVal = fMeta?.normalized_value || fMeta?.extracted_value || "";
    setIsDirty(true);
    setFormFields((prev) => ({
      ...prev,
      [key]: { value: readVal, confirmed: false, notOnDoc: false },
    }));
    if (key === "location") {
      setLocationParts(parseLocationParts(readVal));
    } else if (key === "landowners") {
      if (workspace?.landowners?.length) {
        setLandownersList(workspace.landowners);
      } else {
        setLandownersList([{ owner_name: readVal, sequence_no: 1 }]);
      }
    } else if (key === "crops") {
      if (workspace?.crops?.length) {
        setCropsList(workspace.crops);
      } else {
        setCropsList([{ crop_name: readVal }]);
      }
    }
  };

  const buildPayload = (forSubmit: boolean) => {
    const fieldsPayload = orderedKeys.map((key) => {
      const st = formFields[key] || { value: "", confirmed: false, notOnDoc: false };
      return {
        field_key: key,
        corrected_value: st.notOnDoc ? null : st.value,
        is_confirmed: forSubmit ? true : st.confirmed,
        not_on_document: st.notOnDoc,
      };
    });

    const payload: any = {
      fields: fieldsPayload,
      remarks: forSubmit ? "Verified by verifier" : "Draft saved by verifier",
    };

    if (workspace?.document_type === "CADASTRAL_MAP") {
      payload.cadastral_metadata = cadastralMeta;
      payload.parcels = parcelsList;
    } else if (workspace?.document_type !== "AGREEMENT_OF_SALE") {
      const ownersClean = formFields.landowners?.notOnDoc
        ? []
        : landownersList.filter((o) => o.owner_name.trim() !== "");
      const cropsClean = formFields.crops?.notOnDoc
        ? []
        : cropsList.filter((c) => c.crop_name.trim() !== "");
      payload.landowners = ownersClean;
      payload.crops = cropsClean;
    }
    return payload;
  };

  const handleSaveDraft = async () => {
    if (!token || !documentId || isSubmitting) return;
    setIsSubmitting(true);
    setActionError(null);
    try {
      const res = await fetch(`${API_BASE}/verification/documents/${documentId}/save-draft`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(buildPayload(false)),
      });
      if (!res.ok) throw new Error("Failed to save draft");
      setIsDirty(false);
      const savedTime = new Date().toLocaleTimeString(
        language === "ka" ? "kn-IN" : "en-US",
        { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }
      );
      setLastSavedTime(savedTime);
      showToast(t.toastDraftSaved);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Error saving draft");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSubmitVerification = async () => {
    if (!token || !documentId || isSubmitting) return;
    setIsSubmitting(true);
    setActionError(null);
    try {
      const res = await fetch(`${API_BASE}/verification/documents/${documentId}/submit`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(buildPayload(true)),
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail?.message_en || "Verification submission failed");
      }
      setIsDirty(false);
      showToast(t.toastSubmitted);
      window.setTimeout(() => navigate("/verifier/documents"), 750);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Error submitting verification");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSendBackConfirm = async () => {
    if (!token || !documentId || !sendModalMode || modalRemarks.trim().length < 3) return;
    setIsSubmitting(true);
    setActionError(null);
    try {
      const endpoint =
        sendModalMode === "clearer"
          ? `${API_BASE}/verification/documents/${documentId}/request-clearer-scan`
          : `${API_BASE}/verification/documents/${documentId}/return`;
      const body =
        sendModalMode === "clearer"
          ? { reason: modalReason || "Other", remarks: modalRemarks.trim() }
          : { remarks: modalRemarks.trim() };

      const res = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        throw new Error("Could not process send-back request");
      }
      setSendModalMode(null);
      setIsDirty(false);
      showToast(sendModalMode === "clearer" ? t.toastClearerRequested : t.toastReturnedOcr);
      window.setTimeout(() => navigate("/verifier/documents"), 750);
    } catch (err: unknown) {
      setActionError(err instanceof Error ? err.message : "Error returning document");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCompareWithRtc = async () => {
    if (!token || !documentId || !selectedRtcId) return;
    setIsComparing(true);
    try {
      const res = await fetch(`${API_BASE}/cadastral/compare`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          rtc_document_id: selectedRtcId,
          cadastral_document_id: documentId,
          save_link: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setActionError(data.detail || "Comparison failed.");
        return;
      }
      setComparisonResult(data);
      if (data.matched_parcel_index) {
        setSelectedParcelIndex(data.matched_parcel_index);
      }
    } catch {
      setActionError("Error comparing RTC and cadastral map.");
    } finally {
      setIsComparing(false);
    }
  };

  const startSplitDrag = (e: React.MouseEvent) => {
    e.preventDefault();
    const container = splitContainerRef.current;
    if (!container) return;
    const onMove = (ev: MouseEvent) => {
      const rect = container.getBoundingClientRect();
      const pct = ((ev.clientX - rect.left) / rect.width) * 100;
      setLeftPct(Math.max(30, Math.min(70, pct)));
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-brand-surface text-brand-900 text-sm font-medium">
        {t.loadingWorkspace}
      </div>
    );
  }

  if (errorMsg || !workspace) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center bg-brand-surface p-6 text-center">
        <div className="bg-white border border-[#E7B0A9] text-[#8E1B10] px-6 py-4 rounded-[10px] text-sm mb-4">
          {errorMsg || "Workspace not found"}
        </div>
        <button
          type="button"
          onClick={() => navigate("/verifier/documents")}
          className="px-4 py-2 bg-brand-700 text-white text-xs font-medium rounded-[6px]"
        >
          {t.btnBackToQueue}
        </button>
      </div>
    );
  }

  const isLockedByOther = Boolean(
    workspace.assigned_verifier_id && workspace.assigned_verifier_id !== employee?.id
  );
  const typeLabel = getDocumentTypeDisplay(workspace.document_type, t, language, documentTypes);
  const statusInfo = formatFriendlyWorkspaceStatus(workspace.processing_status, t);

  const totalRequired = orderedKeys.length;
  const doneCount = orderedKeys.filter((k) => formFields[k]?.confirmed).length;
  const flaggedOpenKeys = orderedKeys.filter(
    (k) => isFieldFlagged(k) && !formFields[k]?.confirmed
  );
  const allDone = doneCount === totalRequired;

  const baseImgW = Math.max(280, viewerWidthPx);
  const scaledW = baseImgW * zoom;
  const scaledH = (scaledW * imgSize.height) / Math.max(1, imgSize.width);
  const stageW = rot % 180 ? scaledH : scaledW;
  const stageH = rot % 180 ? scaledW : scaledH;

  const visibleOverlays = workspace.fields.filter(
    (f) => f.bbox && (f.page_number || 1) === currentPage
  );

  const rtcStepLabels: Record<string, string> = {
    survey_hissa: t.stepSurvey,
    landowners: t.stepOwner,
    land_extent: t.stepExtent,
    location: t.stepLocation,
    mutation_number: t.stepMutation,
    crops: t.stepCrop,
  };
  const rtcCardTitles: Record<string, string> = {
    survey_hissa: t.cardSurveyTitle,
    landowners: t.cardOwnerTitle,
    land_extent: t.cardExtentTitle,
    location: t.cardLocationTitle,
    mutation_number: t.cardMutationTitle,
    crops: t.cardCropTitle,
  };
  const cadastralLabels: Record<string, { short: string; full: string }> = {
    cadastral_location: { short: "Location", full: "Jurisdiction & Location" },
    survey_numbers: { short: "Survey", full: "Survey & Hissa Numbers" },
    boundaries_geometry: { short: "Boundaries", full: "Parcel Boundaries & Geometry" },
    map_extent_area: { short: "Extent", full: "Parcel Area & Extent" },
    geo_features: { short: "Features", full: "Roads, Pathways & Water Bodies" },
    orientation_scale: { short: "Scale", full: "North Direction & Scale" },
  };

  const renderConfidencePill = (fMeta?: DocumentFieldDetail) => {
    if (!fMeta) return null;
    const low = fMeta.ocr_confidence < 0.4 || fMeta.requires_human_review;
    const pct = `${Math.round((fMeta.ocr_confidence || 0) * 100)}%`;
    return (
      <span
        className={`text-xs font-medium px-2.5 py-0.5 rounded-full whitespace-nowrap ${
          low ? "bg-[#FBE4E1] text-[#8E1B10]" : "bg-[#EEF2DD] text-[#2E4A27]"
        }`}
      >
        {low ? `${t.needsAttentionBadge} · ${pct}` : pct}
      </span>
    );
  };

  const renderCardActions = (key: string, st: FieldInputState) => (
    <div className="mt-3 pt-2.5 border-t border-[#EDF1E4] flex items-center gap-2">
      {st.confirmed ? (
        <>
          <div className="text-[13px] font-medium text-brand-700">
            ✓ {st.notOnDoc ? t.recordedNotOnDocText : t.confirmedStateText}
          </div>
          <span className="flex-1" />
          {!isLockedByOther && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                editField(key);
              }}
              className="text-xs font-medium text-brand-700 hover:underline"
            >
              {t.editBtnShort}
            </button>
          )}
        </>
      ) : (
        <>
          {!isLockedByOther && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                resetFieldToRead(key);
              }}
              className="text-xs font-medium text-brand-700 hover:underline"
            >
              {t.resetToReadBtn}
            </button>
          )}
          <span className="flex-1" />
          <button
            type="button"
            disabled={isLockedByOther}
            onClick={(e) => {
              e.stopPropagation();
              markNotOnDocument(key);
            }}
            className="border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-3 py-1.5 text-xs font-medium text-brand-900 disabled:opacity-50"
          >
            {t.notOnDocBtn}
          </button>
          <button
            type="button"
            disabled={isLockedByOther}
            onClick={(e) => {
              e.stopPropagation();
              confirmField(key);
            }}
            className="bg-brand-700 hover:bg-brand-900 text-white rounded-[6px] px-3.5 py-1.5 text-xs font-medium disabled:opacity-50"
          >
            {t.confirmBtnShort}
          </button>
        </>
      )}
    </div>
  );

  return (
    <div className="h-screen flex flex-col bg-brand-surface overflow-hidden">
      {/* Slim Workspace Top Bar */}
      <header className="h-14 bg-white border-b border-brand-border px-4 flex items-center gap-3 shrink-0 z-20">
        <button
          type="button"
          onClick={() => navigate("/verifier/documents")}
          title={t.btnBackToQueueArrow}
          aria-label={t.btnBackToQueueArrow}
          className="w-[34px] h-[34px] border border-brand-border bg-white hover:border-brand-500 rounded-[6px] inline-flex items-center justify-center text-brand-900 shrink-0"
        >
          <ArrowLeft className="w-4 h-4" />
        </button>

        <span className="text-sm font-semibold text-brand-900 truncate max-w-[36vw]">
          {workspace.original_filename}
        </span>

        <span className="hidden sm:inline-block px-2 py-0.5 rounded-[4px] bg-[#EEF2DD] text-[#2E4A27] text-xs font-medium shrink-0">
          {typeLabel}
        </span>

        <span
          className={`hidden sm:inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium shrink-0 ${statusInfo.className}`}
        >
          {statusInfo.label}
        </span>

        <div className="flex-1" />

        <button
          type="button"
          onClick={toggleLanguage}
          className="text-xs font-semibold text-brand-900 hover:underline decoration-brand-500 decoration-2 underline-offset-4 px-1.5 py-1"
        >
          {t.languageToggle}
        </button>

        {/* Details Popover */}
        <div className="relative" onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            onClick={() => {
              setDetailsOpen((v) => !v);
              setSendMenuOpen(false);
            }}
            className="h-[34px] px-3 rounded-[6px] border border-brand-border bg-white hover:border-brand-500 text-xs font-medium text-brand-900 inline-flex items-center gap-1"
          >
            <span>{t.btnDetails}</span>
            <ChevronDown className="w-3.5 h-3.5 text-brand-muted" />
          </button>

          {detailsOpen && (
            <div className="absolute right-0 top-10 w-[290px] bg-white border border-brand-border rounded-[10px] shadow-lg p-3.5 text-xs space-y-2 z-30">
              <div className="flex justify-between gap-3">
                <span className="text-brand-muted">{t.drawerDocIdLabel}</span>
                <b className="font-mono text-brand-900 text-right break-all">{workspace.document_id}</b>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-brand-muted">{t.drawerTypeLabel}</span>
                <b className="text-brand-900">{typeLabel}</b>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-brand-muted">{t.colUploadedBy}</span>
                <b className="text-brand-900 text-right">
                  {workspace.uploader_name ? (
                    <>
                      {workspace.uploader_name}{" "}
                      {workspace.uploaded_by_employee_id && (
                        <span className="font-mono font-normal text-brand-muted">
                          ({workspace.uploaded_by_employee_id})
                        </span>
                      )}
                    </>
                  ) : (
                    <span className="font-mono">{workspace.uploaded_by_employee_id || "—"}</span>
                  )}
                </b>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-brand-muted">{t.drawerUploadedLabel}</span>
                <b className="text-brand-900 text-right">{formatDateIST(workspace.uploaded_at, language, true)}</b>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-brand-muted">{t.colAssignedVerifier}</span>
                <b className="text-brand-900 text-right">
                  {workspace.assigned_verifier_name ? (
                    <>
                      {workspace.assigned_verifier_name}{" "}
                      {workspace.assigned_verifier_employee_id && (
                        <span className="font-mono font-normal text-brand-muted">
                          ({workspace.assigned_verifier_employee_id})
                        </span>
                      )}
                    </>
                  ) : (
                    "—"
                  )}
                </b>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-brand-muted">{t.detailsClaimed}</span>
                <b className="text-brand-900 text-right">
                  {workspace.claimed_at ? formatDateIST(workspace.claimed_at, language, true) : "—"}
                </b>
              </div>
              {workspace.verified_at && (
                <div className="flex justify-between gap-3">
                  <span className="text-brand-muted">{t.drawerVerifiedLabel}</span>
                  <b className="text-brand-900 text-right">
                    {formatDateIST(workspace.verified_at, language, true)}
                  </b>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Send Back Dropdown */}
        <div className="relative" onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            disabled={isLockedByOther || isSubmitting}
            onClick={() => {
              setSendMenuOpen((v) => !v);
              setDetailsOpen(false);
            }}
            className="h-[34px] px-3 rounded-[6px] border border-brand-border bg-white hover:border-brand-500 text-xs font-medium text-brand-900 inline-flex items-center gap-1 disabled:opacity-50"
          >
            <span>{t.btnSendBackMenu}</span>
            <ChevronDown className="w-3.5 h-3.5 text-brand-muted" />
          </button>

          {sendMenuOpen && (
            <div className="absolute right-0 top-10 w-[235px] bg-white border border-brand-border rounded-[10px] shadow-lg p-1.5 z-30">
              <button
                type="button"
                onClick={() => {
                  setSendMenuOpen(false);
                  setModalReason(t.reasonRotated);
                  setModalRemarks("");
                  setSendModalMode("return");
                }}
                className="w-full text-left px-3 py-2 rounded-[6px] text-[13px] text-brand-900 hover:bg-brand-surface"
              >
                {t.menuReturnOcr}
              </button>
              <button
                type="button"
                onClick={() => {
                  setSendMenuOpen(false);
                  setModalReason("Blurry or unreadable");
                  setModalRemarks("");
                  setSendModalMode("clearer");
                }}
                className="w-full text-left px-3 py-2 rounded-[6px] text-[13px] text-brand-900 hover:bg-brand-surface"
              >
                {t.menuClearerScan}
              </button>
            </div>
          )}
        </div>
      </header>

      {isLockedByOther && (
        <div className="bg-[#FFF3CD] border-b border-brand-border px-4 py-2 text-xs font-medium text-[#7A5200] flex items-center gap-2 shrink-0">
          <Lock className="w-3.5 h-3.5" />
          <span>{t.readOnlyLockedBanner}</span>
        </div>
      )}

      {actionError && (
        <div className="bg-[#FBE4E1] border-b border-[#E7B0A9] px-4 py-2 text-xs font-medium text-[#8E1B10] flex items-center justify-between shrink-0">
          <span>{actionError}</span>
          <button type="button" onClick={() => setActionError(null)} className="underline ml-4">
            Dismiss
          </button>
        </div>
      )}

      {/* Split Main Pane */}
      <div
        ref={splitContainerRef}
        className="flex-1 flex flex-col lg:flex-row min-h-0 overflow-hidden bg-white"
      >
        {/* Left: Document Viewer */}
        <div
          style={{ flexBasis: `${leftPct}%` }}
          className="min-w-[280px] min-h-[260px] flex flex-col bg-[#EEF2DD] overflow-hidden shrink-0"
        >
          {workspace.document_type === "CADASTRAL_MAP" ? (
            <CadastralMapViewer
              imageUrl={pageImageUrl}
              cadastralMap={
                workspace.cadastral_map
                  ? { ...workspace.cadastral_map, parcels: parcelsList }
                  : null
              }
              selectedParcelIndex={selectedParcelIndex}
              matchedParcelIndex={comparisonResult?.matched_parcel_index ?? null}
              onSelectParcel={setSelectedParcelIndex}
            />
          ) : (
            <>
              <div className="h-11 bg-white border-b border-brand-border px-3 flex items-center gap-1.5 text-xs shrink-0">
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.2).toFixed(2)))}
                  aria-label={t.zoomOut}
                  className="px-2 py-1 border border-brand-border bg-white hover:border-brand-500 rounded-[6px] text-brand-900"
                >
                  <ZoomOut className="w-3.5 h-3.5" />
                </button>
                <span className="min-w-[44px] text-center font-medium text-brand-900 tabular-nums">
                  {Math.round(zoom * 100)}%
                </span>
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.min(3, +(z + 0.2).toFixed(2)))}
                  aria-label={t.zoomIn}
                  className="px-2 py-1 border border-brand-border bg-white hover:border-brand-500 rounded-[6px] text-brand-900"
                >
                  <ZoomIn className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setZoom(1);
                    setRot(0);
                  }}
                  className="px-2.5 py-1 border border-brand-border bg-white hover:border-brand-500 rounded-[6px] text-brand-900 font-medium"
                >
                  {t.fitViewBtn}
                </button>
                <button
                  type="button"
                  onClick={() => setRot((r) => (r + 90) % 360)}
                  className="px-2.5 py-1 border border-brand-border bg-white hover:border-brand-500 rounded-[6px] text-brand-900 font-medium inline-flex items-center gap-1"
                >
                  <RotateCw className="w-3.5 h-3.5" />
                  <span>{t.rotateViewBtn}</span>
                </button>

                {workspace.page_count > 1 && (
                  <div className="ml-auto flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={currentPage <= 1}
                      onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                      className="p-1 border border-brand-border rounded-[6px] bg-white disabled:opacity-40"
                    >
                      <ChevronLeft className="w-3.5 h-3.5" />
                    </button>
                    <span className="text-brand-muted font-medium">
                      {t.pageLabel} {currentPage} {t.ofLabel} {workspace.page_count}
                    </span>
                    <button
                      type="button"
                      disabled={currentPage >= workspace.page_count}
                      onClick={() => setCurrentPage((p) => Math.min(workspace.page_count, p + 1))}
                      className="p-1 border border-brand-border rounded-[6px] bg-white disabled:opacity-40"
                    >
                      <ChevronRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
              </div>

              <div ref={viewerScrollRef} className="flex-1 overflow-auto p-4 relative">
                {imageLoading && (
                  <div className="p-10 text-center text-xs text-brand-muted">{t.loadingWorkspace}</div>
                )}
                {imageError && (
                  <div className="p-10 text-center text-xs text-[#8E1B10] font-medium">
                    {imageError}
                  </div>
                )}
                {pageImageUrl && !imageLoading && (
                  <div
                    ref={stageContainerRef}
                    style={{ width: `${stageW}px`, height: `${stageH}px` }}
                    className="relative mx-auto"
                  >
                    <div
                      style={{
                        width: `${scaledW}px`,
                        height: `${scaledH}px`,
                        left: `${(stageW - scaledW) / 2}px`,
                        top: `${(stageH - scaledH) / 2}px`,
                        transform: `rotate(${rot}deg)`,
                      }}
                      className="absolute bg-white shadow-[0_2px_12px_rgba(6,59,0,0.12)]"
                    >
                      <img
                        src={pageImageUrl}
                        alt={`Page ${currentPage}`}
                        onLoad={(e) => {
                          const img = e.currentTarget;
                          if (img.naturalWidth > 0 && img.naturalHeight > 0) {
                            setImgSize({ width: img.naturalWidth, height: img.naturalHeight });
                          }
                        }}
                        className="w-full h-full block select-none"
                      />
                      {visibleOverlays.map((f) => {
                        const rect = normalizeBboxPercent(f.bbox, imgSize.width, imgSize.height);
                        if (!rect) return null;
                        const isActive = f.field_key === focusedFieldKey;
                        return (
                          <button
                            key={f.field_key}
                            type="button"
                            aria-label={f.field_key}
                            onClick={() => selectField(f.field_key, true)}
                            style={{
                              left: `${rect.left}%`,
                              top: `${rect.top}%`,
                              width: `${rect.width}%`,
                              height: `${rect.height}%`,
                            }}
                            className={`absolute rounded-[3px] border-2 transition-all cursor-pointer ${
                              isActive
                                ? "border-brand-700 bg-brand-500/20"
                                : "border-brand-700/35 bg-brand-700/5 hover:border-brand-700/70"
                            }`}
                          />
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </div>

        {/* Draggable Divider */}
        <div
          onMouseDown={startSplitDrag}
          onDoubleClick={() => setLeftPct(50)}
          title="Drag to resize panels"
          className="hidden lg:block w-[5px] bg-[#DCE2CF] hover:bg-brand-500 cursor-col-resize shrink-0 transition-colors"
        />

        {/* Right: Structured Review Form */}
        <div className="flex-1 min-w-0 flex flex-col overflow-hidden bg-brand-surface">
          {/* Progress Rail */}
          <div className="px-4 py-3 bg-brand-surface border-b border-brand-border/60 flex flex-wrap items-center gap-1.5 shrink-0">
            {workspace.document_type === "AGREEMENT_OF_SALE" ? (
              <div className="text-xs font-semibold text-brand-900">
                {doneCount} / {totalRequired} reviewed
              </div>
            ) : (
              orderedKeys.map((k, idx) => {
                const st = formFields[k] || { value: "", confirmed: false, notOnDoc: false };
                const flagged = isFieldFlagged(k) && !st.confirmed;
                const isCur = k === focusedFieldKey;
                const label =
                  workspace.document_type === "CADASTRAL_MAP"
                    ? cadastralLabels[k]?.short || k
                    : rtcStepLabels[k] || k;
                return (
                  <button
                    key={k}
                    type="button"
                    onClick={() => {
                      setOnlyFlagged(false);
                      selectField(k, true);
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium border transition-colors ${
                      st.confirmed
                        ? "bg-brand-700 border-brand-700 text-white"
                        : flagged
                        ? "bg-[#FBE4E1] border-[#E7B0A9] text-[#8E1B10]"
                        : "bg-white border-brand-border text-brand-900"
                    } ${isCur ? "ring-2 ring-brand-700/35" : ""}`}
                  >
                    <span className="w-[18px] h-[18px] rounded-full bg-brand-900/10 inline-flex items-center justify-center text-[11px]">
                      {st.confirmed ? "✓" : idx + 1}
                    </span>
                    <span>{label}</span>
                  </button>
                );
              })
            )}

            <div className="ml-auto flex items-center gap-3 text-xs text-brand-muted">
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={onlyFlagged}
                  onChange={(e) => setOnlyFlagged(e.target.checked)}
                  className="accent-brand-700"
                />
                <span>{t.onlyFieldsToCheck}</span>
              </label>

              <button
                type="button"
                disabled={flaggedOpenKeys.length === 0}
                onClick={() => {
                  if (flaggedOpenKeys.length > 0) {
                    selectField(flaggedOpenKeys[0], true);
                  }
                }}
                className="font-medium text-brand-700 hover:underline disabled:opacity-40 disabled:no-underline"
              >
                {t.nextFieldToCheck} →
              </button>
            </div>
          </div>

          {/* Scrollable Field Cards */}
          <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
            {workspace.document_type === "CADASTRAL_MAP" ? (
              <>
                {workspace.cadastral_map && (
                  <div className="bg-white border border-brand-border rounded-[10px] p-4 text-xs space-y-1.5">
                    <div className="flex flex-wrap justify-between gap-2 font-semibold text-brand-900">
                      <span>
                        {workspace.cadastral_map.boundary_extraction_status} ({parcelsList.length})
                      </span>
                      <span className="font-mono text-brand-muted">
                        OCR {Math.round((workspace.cadastral_map.ocr_confidence || 0) * 100)}% ·
                        Geom {Math.round((workspace.cadastral_map.geometry_confidence || 0) * 100)}%
                      </span>
                    </div>
                  </div>
                )}

                {/* Map Metadata */}
                <div className="bg-white border border-brand-border rounded-[10px] p-4 space-y-3">
                  <h3 className="text-sm font-semibold text-brand-900">Map metadata and scale</h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                    {(
                      [
                        ["district", "District"],
                        ["taluk", t.talukLabel],
                        ["hobli", t.hobliLabel],
                        ["village", t.villageLabel],
                        ["scale_text", "Scale"],
                      ] as const
                    ).map(([field, label]) => (
                      <div key={field}>
                        <label className="block text-[11px] font-medium text-brand-muted mb-1">
                          {label}
                        </label>
                        <input
                          type="text"
                          disabled={isLockedByOther}
                          value={(cadastralMeta as any)[field]}
                          onChange={(e) => {
                            setIsDirty(true);
                            setCadastralMeta((m) => ({ ...m, [field]: e.target.value }));
                          }}
                          className="w-full h-[36px] px-2.5 border border-brand-border rounded-[6px] text-brand-900"
                        />
                      </div>
                    ))}
                    <div className="flex items-end pb-1.5">
                      <label className="inline-flex items-center gap-2 text-xs font-medium text-brand-900 cursor-pointer">
                        <input
                          type="checkbox"
                          disabled={isLockedByOther}
                          checked={cadastralMeta.north_arrow_detected}
                          onChange={(e) => {
                            setIsDirty(true);
                            setCadastralMeta((m) => ({
                              ...m,
                              north_arrow_detected: e.target.checked,
                            }));
                          }}
                        />
                        <span>North direction detected</span>
                      </label>
                    </div>
                  </div>
                </div>

                {/* Parcels */}
                <div className="bg-white border border-brand-border rounded-[10px] p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-brand-900">
                      Extracted parcels ({parcelsList.length})
                    </h3>
                    {!isLockedByOther && (
                      <button
                        type="button"
                        onClick={() => {
                          setIsDirty(true);
                          const nextIdx =
                            parcelsList.length > 0
                              ? Math.max(...parcelsList.map((p) => p.parcel_index)) + 1
                              : 1;
                          setParcelsList((prev) => [
                            ...prev,
                            {
                              parcel_index: nextIdx,
                              survey_number: "",
                              hissa_number: "",
                              area_text: "",
                              area_acres: null,
                              area_guntas: null,
                              ocr_confidence: 1.0,
                              geometry_confidence: 0.0,
                              is_valid_geometry: false,
                              validation_notes: "Manually added",
                              requires_human_review: true,
                              is_verified: false,
                            },
                          ]);
                          setSelectedParcelIndex(nextIdx);
                        }}
                        className="text-xs font-medium text-brand-700 hover:underline inline-flex items-center gap-1"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        <span>Add parcel</span>
                      </button>
                    )}
                  </div>
                  <div className="space-y-2 max-h-60 overflow-y-auto">
                    {parcelsList.map((p) => (
                      <div
                        key={p.parcel_index}
                        onClick={() => setSelectedParcelIndex(p.parcel_index)}
                        className={`p-2.5 border rounded-[8px] text-xs cursor-pointer ${
                          selectedParcelIndex === p.parcel_index
                            ? "border-brand-700 bg-[#FAFDF4]"
                            : "border-brand-border bg-white"
                        }`}
                      >
                        <div className="flex justify-between font-medium text-brand-900 mb-1.5">
                          <span>Parcel #{p.parcel_index}</span>
                          <span className="font-mono text-[11px] text-brand-muted">
                            OCR {Math.round(p.ocr_confidence * 100)}%
                          </span>
                        </div>
                        <div className="grid grid-cols-3 gap-2">
                          <input
                            type="text"
                            disabled={isLockedByOther}
                            placeholder={t.surveyNoLabel}
                            value={p.survey_number || ""}
                            onChange={(e) => {
                              setIsDirty(true);
                              setParcelsList((prev) =>
                                prev.map((it) =>
                                  it.parcel_index === p.parcel_index
                                    ? { ...it, survey_number: e.target.value }
                                    : it
                                )
                              );
                            }}
                            className="p-1.5 border border-brand-border rounded-[6px]"
                          />
                          <input
                            type="text"
                            disabled={isLockedByOther}
                            placeholder={t.hissaNoLabel}
                            value={p.hissa_number || ""}
                            onChange={(e) => {
                              setIsDirty(true);
                              setParcelsList((prev) =>
                                prev.map((it) =>
                                  it.parcel_index === p.parcel_index
                                    ? { ...it, hissa_number: e.target.value }
                                    : it
                                )
                              );
                            }}
                            className="p-1.5 border border-brand-border rounded-[6px]"
                          />
                          <input
                            type="text"
                            disabled={isLockedByOther}
                            placeholder="Area"
                            value={p.area_text || ""}
                            onChange={(e) => {
                              setIsDirty(true);
                              setParcelsList((prev) =>
                                prev.map((it) =>
                                  it.parcel_index === p.parcel_index
                                    ? { ...it, area_text: e.target.value }
                                    : it
                                )
                              );
                            }}
                            className="p-1.5 border border-brand-border rounded-[6px]"
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* 6 Cadastral Field Groups */}
                {CADASTRAL_FIELD_ORDER.map((k, idx) => {
                  const st = formFields[k] || { value: "", confirmed: false, notOnDoc: false };
                  if (onlyFlagged && (!isFieldFlagged(k) || st.confirmed)) return null;
                  const fMeta = workspace.fields.find((f) => f.field_key === k);
                  const readVal = fMeta?.normalized_value || fMeta?.extracted_value || null;
                  const disabled = isLockedByOther || st.confirmed;
                  return (
                    <div
                      key={k}
                      ref={(el) => {
                        cardRefs.current[k] = el;
                      }}
                      onClick={() => selectField(k, false)}
                      className={`bg-white rounded-[10px] p-4 border transition-colors ${
                        focusedFieldKey === k
                          ? "border-brand-700 shadow-[0_0_0_2px_rgba(38,98,16,0.12)]"
                          : "border-brand-border"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 mb-3">
                        <h3 className="text-sm font-semibold text-brand-900">
                          {idx + 1}. {cadastralLabels[k]?.full || k}
                        </h3>
                        {renderConfidencePill(fMeta)}
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                        <div>
                          <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-brand-muted mb-1">
                            {t.readFromDocLabel}
                          </div>
                          <div className="min-h-[38px] px-3 py-2 rounded-[6px] border border-brand-border bg-[#F9FBF3] text-[13px] text-brand-900">
                            {readVal || <span className="italic text-brand-muted">{t.nothingWasRead}</span>}
                          </div>
                        </div>
                        <div>
                          <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-brand-muted mb-1">
                            {t.verifiedValueLabel}
                          </div>
                          <input
                            type="text"
                            disabled={disabled}
                            value={st.value}
                            onChange={(e) => updateFieldValue(k, e.target.value)}
                            className="w-full min-h-[38px] px-3 py-2 rounded-[6px] border border-brand-border bg-white text-[13px] text-brand-900 disabled:bg-[#F5F8EC] disabled:text-brand-muted"
                          />
                        </div>
                      </div>
                      {renderCardActions(k, st)}
                    </div>
                  );
                })}

                {/* RTC Comparison */}
                <div className="bg-white border border-brand-border rounded-[10px] p-4 space-y-3">
                  <div className="flex items-center gap-2 text-sm font-semibold text-brand-900">
                    <GitCompare className="w-4 h-4 text-brand-700" />
                    <span>{t.rtcComparisonTitle}</span>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <select
                      value={selectedRtcId}
                      onChange={(e) => setSelectedRtcId(e.target.value)}
                      className="flex-1 min-w-[200px] h-[38px] px-3 border border-brand-border rounded-[6px] text-xs text-brand-900 bg-white"
                    >
                      {rtcCandidates.length === 0 ? (
                        <option value="">No processed RTC documents available</option>
                      ) : (
                        rtcCandidates.map((c) => (
                          <option key={c.document_id} value={c.document_id}>
                            {c.original_filename} — Sy.{c.survey_number || "?"} ({c.village || "—"})
                          </option>
                        ))
                      )}
                    </select>
                    <button
                      type="button"
                      disabled={!selectedRtcId || isComparing}
                      onClick={handleCompareWithRtc}
                      className="h-[38px] px-4 rounded-[6px] bg-brand-700 hover:bg-brand-900 text-white text-xs font-medium disabled:opacity-50"
                    >
                      {isComparing ? "..." : t.compareWithRtcBtn}
                    </button>
                  </div>
                  {comparisonResult && (
                    <div className="p-3 bg-[#F9FBF3] border border-brand-border rounded-[8px] text-xs space-y-1.5">
                      <div className="flex justify-between font-semibold text-brand-900">
                        <span>{comparisonResult.match_status}</span>
                        <span>{Math.round(comparisonResult.match_confidence * 100)}%</span>
                      </div>
                      {(comparisonResult.mismatches || []).map((m: string, idx: number) => (
                        <div key={idx} className="text-[#8E1B10] bg-[#FBE4E1] px-2 py-1 rounded">
                          {m}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            ) : workspace.document_type === "AGREEMENT_OF_SALE" ? (
              <>
                {workspace.agreement_of_sale?.match_notes && (
                  <div className="bg-white border border-brand-border rounded-[10px] p-3.5 text-xs text-brand-900">
                    {workspace.agreement_of_sale.match_notes}
                  </div>
                )}

                {AGREEMENT_SECTIONS.map((sec) => (
                  <div key={sec.id} className="space-y-3">
                    <h4 className="text-xs font-semibold uppercase tracking-wider text-brand-muted px-1">
                      {sec.title}
                    </h4>
                    {sec.items.map((item, idx) => {
                      const st = formFields[item.key] || {
                        value: "",
                        confirmed: false,
                        notOnDoc: false,
                      };
                      if (onlyFlagged && (!isFieldFlagged(item.key) || st.confirmed)) return null;
                      const fMeta = workspace.fields.find((f) => f.field_key === item.key);
                      const readVal = fMeta?.normalized_value || fMeta?.extracted_value || null;
                      const disabled = isLockedByOther || st.confirmed;
                      return (
                        <div
                          key={item.key}
                          ref={(el) => {
                            cardRefs.current[item.key] = el;
                          }}
                          onClick={() => selectField(item.key, false)}
                          className={`bg-white rounded-[10px] p-4 border transition-colors ${
                            focusedFieldKey === item.key
                              ? "border-brand-700 shadow-[0_0_0_2px_rgba(38,98,16,0.12)]"
                              : "border-brand-border"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2 mb-3">
                            <h3 className="text-sm font-semibold text-brand-900">
                              {idx + 1}. {item.label}
                            </h3>
                            {renderConfidencePill(fMeta)}
                          </div>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                            <div>
                              <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-brand-muted mb-1">
                                {t.readFromDocLabel}
                              </div>
                              <div className="min-h-[38px] px-3 py-2 rounded-[6px] border border-brand-border bg-[#F9FBF3] text-[13px] text-brand-900 break-words">
                                {readVal || (
                                  <span className="italic text-brand-muted">{t.nothingWasRead}</span>
                                )}
                              </div>
                            </div>
                            <div>
                              <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-brand-muted mb-1">
                                {t.verifiedValueLabel}
                              </div>
                              <input
                                type="text"
                                disabled={disabled}
                                placeholder={item.placeholder}
                                value={st.value}
                                onChange={(e) => updateFieldValue(item.key, e.target.value)}
                                className="w-full min-h-[38px] px-3 py-2 rounded-[6px] border border-brand-border bg-white text-[13px] text-brand-900 disabled:bg-[#F5F8EC] disabled:text-brand-muted"
                              />
                            </div>
                          </div>
                          {renderCardActions(item.key, st)}
                        </div>
                      );
                    })}
                  </div>
                ))}
              </>
            ) : (
              /* Standard RTC 6 Field Cards */
              RTC_FIELD_ORDER.map((key, idx) => {
                const st = formFields[key] || { value: "", confirmed: false, notOnDoc: false };
                if (onlyFlagged && (!isFieldFlagged(key) || st.confirmed)) return null;
                const fMeta = workspace.fields.find((f) => f.field_key === key);
                const readVal = fMeta?.normalized_value || fMeta?.extracted_value || null;
                const disabled = isLockedByOther || st.confirmed;

                return (
                  <div
                    key={key}
                    ref={(el) => {
                      cardRefs.current[key] = el;
                    }}
                    onClick={() => selectField(key, false)}
                    className={`bg-white rounded-[10px] p-4 border transition-colors ${
                      focusedFieldKey === key
                        ? "border-brand-700 shadow-[0_0_0_2px_rgba(38,98,16,0.12)]"
                        : "border-brand-border"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-3">
                      <h3 className="text-sm font-semibold text-brand-900">
                        {idx + 1}. {rtcCardTitles[key]}
                      </h3>
                      {renderConfidencePill(fMeta)}
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                      <div>
                        <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-brand-muted mb-1">
                          {t.readFromDocLabel}
                        </div>
                        <div className="min-h-[38px] px-3 py-2 rounded-[6px] border border-brand-border bg-[#F9FBF3] text-[13px] text-brand-900 break-words">
                          {readVal || (
                            <span className="italic text-brand-muted">{t.nothingWasRead}</span>
                          )}
                        </div>
                      </div>

                      <div>
                        <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-brand-muted mb-1">
                          {t.verifiedValueLabel}
                        </div>

                        {key === "landowners" ? (
                          <div className="space-y-1.5">
                            {landownersList.map((owner, oIdx) => (
                              <input
                                key={oIdx}
                                type="text"
                                disabled={disabled}
                                placeholder={t.ownerNameLabel}
                                value={owner.owner_name}
                                onChange={(e) => {
                                  const next = landownersList.map((row, j) =>
                                    j === oIdx ? { ...row, owner_name: e.target.value } : row
                                  );
                                  setLandownersList(next);
                                  updateFieldValue(
                                    "landowners",
                                    next.map((r) => r.owner_name.trim()).filter(Boolean).join("; ")
                                  );
                                }}
                                className="w-full min-h-[38px] px-3 py-2 rounded-[6px] border border-brand-border bg-white text-[13px] text-brand-900 disabled:bg-[#F5F8EC] disabled:text-brand-muted"
                              />
                            ))}
                            {!disabled && (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setIsDirty(true);
                                  setLandownersList((prev) => [
                                    ...prev,
                                    { owner_name: "", sequence_no: prev.length + 1 },
                                  ]);
                                }}
                                className="text-xs font-medium text-brand-700 hover:underline pt-0.5"
                              >
                                {t.addAnotherOwnerBtn}
                              </button>
                            )}
                          </div>
                        ) : key === "location" ? (
                          <div className="grid grid-cols-3 gap-2">
                            {(
                              [
                                [0, t.villageLabel],
                                [1, t.hobliLabel],
                                [2, t.talukLabel],
                              ] as const
                            ).map(([pos, ph]) => (
                              <input
                                key={pos}
                                type="text"
                                disabled={disabled}
                                placeholder={ph}
                                value={locationParts[pos]}
                                onChange={(e) => {
                                  const nextParts: [string, string, string] = [...locationParts] as [
                                    string,
                                    string,
                                    string,
                                  ];
                                  nextParts[pos] = e.target.value;
                                  setLocationParts(nextParts);
                                  updateFieldValue(
                                    "location",
                                    nextParts.map((s) => s.trim()).filter(Boolean).join(", ")
                                  );
                                }}
                                className="w-full min-h-[38px] px-2.5 py-2 rounded-[6px] border border-brand-border bg-white text-[13px] text-brand-900 disabled:bg-[#F5F8EC] disabled:text-brand-muted"
                              />
                            ))}
                          </div>
                        ) : key === "crops" ? (
                          <div className="space-y-1.5">
                            {cropsList.map((crop, cIdx) => (
                              <div key={cIdx} className="grid grid-cols-[2fr_1fr_1fr] gap-2">
                                <input
                                  type="text"
                                  disabled={disabled}
                                  placeholder={t.cropNameLabel}
                                  value={crop.crop_name}
                                  onChange={(e) => {
                                    const next = cropsList.map((r, j) =>
                                      j === cIdx ? { ...r, crop_name: e.target.value } : r
                                    );
                                    setCropsList(next);
                                    updateFieldValue(
                                      "crops",
                                      next.map((r) => r.crop_name.trim()).filter(Boolean).join("; ")
                                    );
                                  }}
                                  className="min-h-[38px] px-2.5 py-2 rounded-[6px] border border-brand-border bg-white text-[13px] text-brand-900 disabled:bg-[#F5F8EC] disabled:text-brand-muted"
                                />
                                <input
                                  type="text"
                                  disabled={disabled}
                                  placeholder={t.acresLabel}
                                  value={
                                    crop.cultivated_acres !== null &&
                                    crop.cultivated_acres !== undefined
                                      ? String(crop.cultivated_acres)
                                      : ""
                                  }
                                  onChange={(e) => {
                                    setIsDirty(true);
                                    const val = e.target.value;
                                    setCropsList((prev) =>
                                      prev.map((r, j) =>
                                        j === cIdx
                                          ? {
                                              ...r,
                                              cultivated_acres: val ? parseFloat(val) : null,
                                            }
                                          : r
                                      )
                                    );
                                  }}
                                  className="min-h-[38px] px-2.5 py-2 rounded-[6px] border border-brand-border bg-white text-[13px] text-brand-900 disabled:bg-[#F5F8EC] disabled:text-brand-muted"
                                />
                                <input
                                  type="text"
                                  disabled={disabled}
                                  placeholder={t.guntasLabel}
                                  value={
                                    crop.cultivated_guntas !== null &&
                                    crop.cultivated_guntas !== undefined
                                      ? String(crop.cultivated_guntas)
                                      : ""
                                  }
                                  onChange={(e) => {
                                    setIsDirty(true);
                                    const val = e.target.value;
                                    setCropsList((prev) =>
                                      prev.map((r, j) =>
                                        j === cIdx
                                          ? {
                                              ...r,
                                              cultivated_guntas: val ? parseFloat(val) : null,
                                            }
                                          : r
                                      )
                                    );
                                  }}
                                  className="min-h-[38px] px-2.5 py-2 rounded-[6px] border border-brand-border bg-white text-[13px] text-brand-900 disabled:bg-[#F5F8EC] disabled:text-brand-muted"
                                />
                              </div>
                            ))}
                            {!disabled && (
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setIsDirty(true);
                                  setCropsList((prev) => [...prev, { crop_name: "" }]);
                                }}
                                className="text-xs font-medium text-brand-700 hover:underline pt-0.5"
                              >
                                {t.addAnotherCropBtn}
                              </button>
                            )}
                          </div>
                        ) : (
                          <input
                            type="text"
                            disabled={disabled}
                            placeholder={
                              key === "survey_hissa"
                                ? t.placeholderSurveyHissa
                                : key === "land_extent"
                                ? t.placeholderAcresGuntas
                                : t.placeholderMutation
                            }
                            value={st.value}
                            onChange={(e) => updateFieldValue(key, e.target.value)}
                            className="w-full min-h-[38px] px-3 py-2 rounded-[6px] border border-brand-border bg-white text-[13px] text-brand-900 disabled:bg-[#F5F8EC] disabled:text-brand-muted"
                          />
                        )}
                      </div>
                    </div>

                    {renderCardActions(key, st)}
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>

      {/* Bottom Sticky Action Bar */}
      <footer className="h-[58px] bg-white border-t border-brand-border px-5 flex items-center gap-3 shrink-0 z-10">
        <div className="flex-1 text-[13px] text-brand-muted truncate">
          <b className="font-semibold text-brand-900">
            {t.reviewedOfTotal
              .replace("{done}", String(doneCount))
              .replace("{total}", String(totalRequired))}
          </b>
          {" · "}
          {flaggedOpenKeys.length > 0 ? (
            <span className="text-[#8E1B10] font-medium">
              {t.flaggedOpenCount.replace("{n}", String(flaggedOpenKeys.length))}
            </span>
          ) : (
            <span>{t.noFlaggedOpen}</span>
          )}
          {isDirty ? (
            <span className="text-[#7A5200] font-medium"> · {t.unsavedChangesLabel}</span>
          ) : lastSavedTime ? (
            <span> · {t.savedAtLabel.replace("{time}", lastSavedTime)}</span>
          ) : null}
        </div>

        <button
          type="button"
          disabled={isLockedByOther || isSubmitting}
          onClick={handleSaveDraft}
          className="border border-brand-border bg-white hover:border-brand-500 rounded-[6px] px-4 py-2 text-[13px] font-medium text-brand-900 disabled:opacity-50"
        >
          {t.btnSaveDraft}
        </button>

        <button
          type="button"
          disabled={!allDone || isLockedByOther || isSubmitting}
          title={!allDone ? t.submitDisabledHint : ""}
          onClick={handleSubmitVerification}
          className="bg-brand-700 hover:bg-brand-900 text-white rounded-[6px] px-4 py-2 text-[13px] font-medium disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
        >
          {t.btnSubmitVerification}
        </button>
      </footer>

      {/* Send Back Modal */}
      {sendModalMode && (
        <div className="fixed inset-0 bg-[#063B00]/45 flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-[12px] border border-brand-border max-w-[440px] w-full p-6 shadow-xl">
            <h2 className="text-lg font-semibold text-brand-900">
              {sendModalMode === "clearer" ? t.menuClearerScan : t.menuReturnOcr}
            </h2>
            <p className="mt-2 text-sm text-brand-muted leading-relaxed">
              {sendModalMode === "clearer" ? t.dlgClearerDesc : t.dlgReturnDesc}
            </p>

            <div className="mt-3.5 flex flex-wrap gap-1.5">
              {(sendModalMode === "clearer"
                ? [
                    { key: "Blurry or unreadable", label: t.reasonBlurry },
                    { key: "Page cut off", label: t.reasonCutOff },
                    { key: "Wrong document type", label: t.reasonWrongType },
                    { key: "Other", label: t.reasonOther },
                  ]
                : [
                    { key: t.reasonRotated, label: t.reasonRotated },
                    { key: t.reasonPoorText, label: t.reasonPoorText },
                    { key: t.reasonMissingFields, label: t.reasonMissingFields },
                    { key: t.reasonOther, label: t.reasonOther },
                  ]
              ).map((chip) => {
                const active = modalReason === chip.key;
                return (
                  <button
                    key={chip.key}
                    type="button"
                    onClick={() => {
                      setModalReason(chip.key);
                      if (!modalRemarks.trim()) {
                        setModalRemarks(chip.label);
                      }
                    }}
                    className={`rounded-full px-3 py-1 text-xs font-medium border transition-colors ${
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

            <textarea
              rows={3}
              value={modalRemarks}
              onChange={(e) => setModalRemarks(e.target.value)}
              placeholder={t.remarksRequiredPlaceholder}
              className="mt-3 w-full border border-brand-border rounded-[8px] p-3 text-sm text-brand-900 focus:outline-none focus:border-brand-500"
            />

            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setSendModalMode(null)}
                className="border border-brand-border bg-white rounded-[6px] px-4 py-2 text-sm font-medium text-brand-900"
              >
                {t.btnCancel}
              </button>
              <button
                type="button"
                disabled={isSubmitting || modalRemarks.trim().length < 3}
                onClick={handleSendBackConfirm}
                className="bg-brand-700 hover:bg-brand-900 text-white rounded-[6px] px-4 py-2 text-sm font-medium disabled:opacity-45"
              >
                {sendModalMode === "clearer" ? t.btnSendRequestAction : t.btnReturnDocAction}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Toast */}
      {toastMsg && (
        <div
          role="status"
          className="fixed bottom-20 right-6 bg-brand-900 text-white px-4 py-2.5 rounded-[8px] text-[13px] font-medium shadow-lg z-50"
        >
          {toastMsg}
        </div>
      )}
    </div>
  );
};
