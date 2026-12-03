import React, { useEffect, useState, useCallback } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useAuth, API_BASE } from "../context/AuthContext";
import { useLanguage } from "../i18n/LanguageContext";
import { StatusBadge } from "../components/StatusBadge";
import { CadastralMapViewer, type CadastralMapData, type CadastralParcelItem } from "../components/CadastralMapViewer";
import {
  ArrowLeft,
  ZoomIn,
  ZoomOut,
  Maximize2,
  ChevronLeft,
  ChevronRight,
  CheckCircle,
  AlertTriangle,
  Save,
  Send,
  RotateCcw,
  Plus,
  Trash2,
  History,
  Lock,
  GitCompare,
} from "lucide-react";

interface DocumentFieldDetail {
  id: string;
  field_key: string;
  extracted_value: string | null;
  normalized_value: string | null;
  corrected_value: string | null;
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
  claimed_at: string | null;
  assigned_verifier_id: string | null;
  assigned_verifier_name: string | null;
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
    certificate_number: string | null;
    certificate_issue_date: string | null;
    account_reference: string | null;
    unique_document_reference: string | null;
    purchased_by: string | null;
    description_of_document: string | null;
    description: string | null;
    consideration_price: string | null;
    seller_name: string | null;
    buyer_name: string | null;
    stamp_duty_paid_by: string | null;
    stamp_duty_amount: string | null;
    agreement_type: string | null;
    agreement_date: string | null;
    overall_confidence: number | null;
    is_verified: boolean;
    matched_rtc_record_id: string | null;
    matched_cadastral_parcel_id: string | null;
    matched_landowner_id: string | null;
    match_notes: string | null;
  } | null;
  verification_history: Array<{
    id: string;
    verifier_name: string;
    field_key: string | null;
    previous_value: string | null;
    new_value: string | null;
    action: string;
    remarks: string | null;
    created_at: string;
  }>;
}

export const VerificationWorkspace: React.FC = () => {
  const { documentId } = useParams<{ documentId: string }>();
  const { employee, token } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();

  const [workspace, setWorkspace] = useState<WorkspaceData | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Document Viewer States
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [zoom, setZoom] = useState<number>(100);
  const [focusedFieldKey, setFocusedFieldKey] = useState<string | null>(null);
  const [pageImageUrl, setPageImageUrl] = useState<string | null>(null);
  const [imageLoading, setImageLoading] = useState<boolean>(false);
  const [imageError, setImageError] = useState<string | null>(null);

  // Form Fields State
  const [formFields, setFormFields] = useState<Record<string, { value: string; confirmed: boolean }>>({
    survey_hissa: { value: "", confirmed: false },
    landowners: { value: "", confirmed: false },
    land_extent: { value: "", confirmed: false },
    location: { value: "", confirmed: false },
    mutation_number: { value: "", confirmed: false },
    crops: { value: "", confirmed: false },
  });

  const [landownersList, setLandownersList] = useState<Landowner[]>([]);
  const [cropsList, setCropsList] = useState<Crop[]>([]);

  // Cadastral Map State
  const [cadastralMeta, setCadastralMeta] = useState<{
    district: string;
    taluk: string;
    hobli: string;
    village: string;
    scale_text: string;
    north_arrow_detected: boolean;
  }>({ district: "", taluk: "", hobli: "", village: "", scale_text: "", north_arrow_detected: false });
  const [parcelsList, setParcelsList] = useState<CadastralParcelItem[]>([]);
  const [selectedParcelIndex, setSelectedParcelIndex] = useState<number | null>(null);
  const [rtcCandidates, setRtcCandidates] = useState<Array<any>>([]);
  const [selectedRtcId, setSelectedRtcId] = useState<string>("");
  const [comparisonResult, setComparisonResult] = useState<any>(null);
  const [isComparing, setIsComparing] = useState<boolean>(false);

  // Reprocess Modal
  const [isReturnModalOpen, setIsReturnModalOpen] = useState<boolean>(false);
  const [returnRemarks, setReturnRemarks] = useState<string>("");
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  const fetchWorkspace = useCallback(async () => {
    if (!token || !documentId) return;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`${API_BASE}/verification/documents/${documentId}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new Error("Failed to load verification workspace");
      }
      const data: WorkspaceData = await res.json();
      setWorkspace(data);

      // Initialize form values from fields (RTC, Cadastral Map, or Agreement of Sale)
      const isCadastral = data.document_type === "CADASTRAL_MAP";
      const isAgreement = data.document_type === "AGREEMENT_OF_SALE";
      const newFormFields: Record<string, { value: string; confirmed: boolean }> = isCadastral
        ? {
            cadastral_location: { value: "", confirmed: false },
            survey_numbers: { value: "", confirmed: false },
            boundaries_geometry: { value: "", confirmed: false },
            map_extent_area: { value: "", confirmed: false },
            geo_features: { value: "", confirmed: false },
            orientation_scale: { value: "", confirmed: false },
          }
        : isAgreement
        ? {
            certificate_number: { value: "", confirmed: false },
            certificate_issue_date: { value: "", confirmed: false },
            account_reference: { value: "", confirmed: false },
            unique_document_reference: { value: "", confirmed: false },
            purchased_by: { value: "", confirmed: false },
            description_of_document: { value: "", confirmed: false },
            description: { value: "", confirmed: false },
            consideration_price: { value: "", confirmed: false },
            seller_name: { value: "", confirmed: false },
            buyer_name: { value: "", confirmed: false },
            stamp_duty_paid_by: { value: "", confirmed: false },
            stamp_duty_amount: { value: "", confirmed: false },
            agreement_type: { value: "", confirmed: false },
            agreement_date: { value: "", confirmed: false },
          }
        : {
            survey_hissa: { value: "", confirmed: false },
            landowners: { value: "", confirmed: false },
            land_extent: { value: "", confirmed: false },
            location: { value: "", confirmed: false },
            mutation_number: { value: "", confirmed: false },
            crops: { value: "", confirmed: false },
          };

      data.fields.forEach((f) => {
        newFormFields[f.field_key] = {
          value: f.corrected_value !== null ? f.corrected_value : (f.normalized_value || ""),
          confirmed: false,
        };
      });

      setFormFields(newFormFields);
      setLandownersList(
        data.landowners.length > 0
          ? data.landowners
          : [{ owner_name: "", sequence_no: 1 }]
      );
      setCropsList(
        data.crops.length > 0
          ? data.crops
          : [{ crop_name: "" }]
      );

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

        // Fetch RTC candidates for comparison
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
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : "Error fetching workspace");
    } finally {
      setIsLoading(false);
    }
  }, [documentId, token]);

  useEffect(() => {
    fetchWorkspace();
  }, [fetchWorkspace]);

  // Authenticated page image fetching (convert blob to object URL)
  useEffect(() => {
    if (!token || !workspace?.document_id) return;
    let active = true;
    let objectUrl: string | null = null;

    const fetchImage = async () => {
      setImageLoading(true);
      setImageError(null);
      try {
        const res = await fetch(
          `${API_BASE}/verification/documents/${workspace.document_id}/pages/${currentPage}/image`,
          {
            headers: { Authorization: `Bearer ${token}` },
          }
        );
        if (!res.ok) {
          throw new Error("Failed to load document page image");
        }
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
        if (active) {
          setImageLoading(false);
        }
      }
    };

    fetchImage();

    return () => {
      active = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [token, workspace?.document_id, currentPage]);

  // Field change helpers
  const handleFieldChange = (key: string, val: string) => {
    setFormFields((prev) => ({
      ...prev,
      [key]: { ...prev[key], value: val },
    }));
  };

  const toggleConfirm = (key: string) => {
    setFormFields((prev) => ({
      ...prev,
      [key]: { ...prev[key], confirmed: !prev[key]?.confirmed },
    }));
  };

  // Landowners helpers
  const handleAddOwner = () => {
    setLandownersList((prev) => [
      ...prev,
      { owner_name: "", sequence_no: prev.length + 1 },
    ]);
  };

  const handleRemoveOwner = (index: number) => {
    setLandownersList((prev) => prev.filter((_, idx) => idx !== index));
  };

  const handleOwnerChange = (index: number, name: string) => {
    setLandownersList((prev) => {
      const updated = [...prev];
      updated[index].owner_name = name;
      return updated;
    });
  };

  // Crops helpers
  const handleAddCrop = () => {
    setCropsList((prev) => [...prev, { crop_name: "" }]);
  };

  const handleRemoveCrop = (index: number) => {
    setCropsList((prev) => prev.filter((_, idx) => idx !== index));
  };

  const handleCropChange = (index: number, name: string, acres?: string, guntas?: string) => {
    setCropsList((prev) => {
      const updated = [...prev];
      updated[index] = {
        ...updated[index],
        crop_name: name,
        cultivated_acres: acres ? parseFloat(acres) : updated[index].cultivated_acres,
        cultivated_guntas: guntas ? parseFloat(guntas) : updated[index].cultivated_guntas,
      };
      return updated;
    });
  };

  // Save Draft
  const handleSaveDraft = async () => {
    if (!token || !documentId) return;
    setIsSubmitting(true);
    try {
      const payload: any = {
        fields: Object.entries(formFields).map(([key, v]) => ({
          field_key: key,
          corrected_value: v.value,
          is_confirmed: v.confirmed,
        })),
        landowners: landownersList,
        crops: cropsList,
        remarks: "Draft saved by verifier",
      };
      if (workspace?.document_type === "CADASTRAL_MAP") {
        payload.cadastral_metadata = cadastralMeta;
        payload.parcels = parcelsList;
      }

      const res = await fetch(`${API_BASE}/verification/documents/${documentId}/save-draft`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        throw new Error("Failed to save draft");
      }
      alert("Verification draft saved successfully.");
      fetchWorkspace();
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "Error saving draft");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Submit Verification
  const handleSubmitVerification = async () => {
    if (!token || !documentId) return;

    // Check all 6 groups confirmed
    const unconfirmed = Object.entries(formFields).filter(([, v]) => !v.confirmed);
    if (unconfirmed.length > 0) {
      alert(`All 6 field groups must be reviewed and confirmed before submitting. Unconfirmed: ${unconfirmed.map(([k]) => k).join(", ")}`);
      return;
    }

    const confirmMsg =
      workspace?.document_type === "CADASTRAL_MAP"
        ? "Are you sure you want to approve and verify this digitized cadastral map?"
        : "Are you sure you want to approve and legally certify this RTC land record?";
    if (!window.confirm(confirmMsg)) {
      return;
    }

    setIsSubmitting(true);
    try {
      const payload: any = {
        fields: Object.entries(formFields).map(([key, v]) => ({
          field_key: key,
          corrected_value: v.value,
          is_confirmed: true,
        })),
        landowners: landownersList,
        crops: cropsList,
        remarks: "Legally approved by verifier",
      };
      if (workspace?.document_type === "CADASTRAL_MAP") {
        payload.cadastral_metadata = cadastralMeta;
        payload.parcels = parcelsList;
      }

      const res = await fetch(`${API_BASE}/verification/documents/${documentId}/submit`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData.detail?.message_en || "Verification submission failed");
      }

      alert("Document legally verified and approved.");
      navigate("/verifier");
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "Error submitting verification");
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
        alert(data.detail || "Comparison failed.");
        return;
      }
      setComparisonResult(data);
      if (data.matched_parcel_index) {
        setSelectedParcelIndex(data.matched_parcel_index);
      }
    } catch {
      alert("Error comparing RTC and cadastral map.");
    } finally {
      setIsComparing(false);
    }
  };

  const handleParcelEdit = (parcelIdx: number, patch: Partial<CadastralParcelItem>) => {
    setParcelsList((prev) =>
      prev.map((p) => (p.parcel_index === parcelIdx ? { ...p, ...patch } : p))
    );
  };

  const handleAddManualParcel = () => {
    const nextIdx = parcelsList.length > 0 ? Math.max(...parcelsList.map((p) => p.parcel_index)) + 1 : 1;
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
        validation_notes: "Manually added by verifier",
        requires_human_review: true,
        is_verified: false,
      },
    ]);
    setSelectedParcelIndex(nextIdx);
  };

  // Return for Reprocessing
  const handleReturnSubmit = async () => {
    if (!token || !documentId) return;
    if (!returnRemarks.trim()) {
      alert(t.remarksRequiredError);
      return;
    }

    setIsSubmitting(true);
    try {
      const res = await fetch(`${API_BASE}/verification/documents/${documentId}/return`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ remarks: returnRemarks.trim() }),
      });

      if (!res.ok) {
        throw new Error("Failed to return document for reprocessing");
      }

      alert("Document returned to OCR queue for reprocessing.");
      navigate("/verifier");
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "Error returning document");
    } finally {
      setIsSubmitting(false);
      setIsReturnModalOpen(false);
    }
  };

  // Review progress computation
  const fieldKeys = Object.keys(formFields);
  const totalRequiredGroups = fieldKeys.length > 0 ? fieldKeys.length : 6;
  const confirmedCount = Object.values(formFields).filter((f) => f.confirmed).length;
  const allConfirmed = confirmedCount === totalRequiredGroups;

  // Selected field bbox
  const selectedField = workspace?.fields.find((f) => f.field_key === focusedFieldKey);
  const bboxData = selectedField?.bbox;

  if (isLoading) {
    return (
      <div className="min-h-[80vh] flex items-center justify-center text-bhoomi-dark text-sm font-medium">
        {t.loadingWorkspace}
      </div>
    );
  }

  if (errorMsg || !workspace) {
    return (
      <div className="max-w-4xl mx-auto p-6 text-center">
        <div className="bg-red-50 text-red-700 p-4 rounded border border-red-200 text-sm mb-4">
          {errorMsg || "Workspace not found"}
        </div>
        <button
          onClick={() => navigate("/verifier")}
          className="px-4 py-2 bg-bhoomi-primary text-white text-xs font-semibold rounded"
        >
          {t.btnBackToQueue}
        </button>
      </div>
    );
  }

  const isLockedByOther = Boolean(
    workspace.assigned_verifier_id && workspace.assigned_verifier_id !== employee?.id
  );

  return (
    <div className="h-[calc(100vh-64px)] flex flex-col bg-gray-50 overflow-hidden">
      {/* Top Action & Navigation Bar */}
      <header className="bg-white border-b border-bhoomi-border px-4 py-2.5 flex items-center justify-between shrink-0 shadow-sm z-10">
        <div className="flex items-center space-x-3">
          <button
            onClick={() => navigate("/verifier")}
            className="p-1.5 hover:bg-gray-100 rounded text-gray-600 transition-colors"
            title={t.btnBackToQueue}
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <div className="flex items-center space-x-2">
              <span className="font-bold text-sm text-bhoomi-dark">
                {workspace.original_filename}
              </span>
              <StatusBadge status={workspace.processing_status} />
            </div>
            <div className="text-[11px] text-gray-500 font-mono">
              ID: {workspace.document_id} • Assigned: {workspace.assigned_verifier_name || "You"}
            </div>
          </div>
        </div>

        {/* Progress & Action Buttons */}
        <div className="flex items-center space-x-3">
          <div className="hidden md:flex items-center space-x-2 bg-bhoomi-bg px-3 py-1 rounded border border-bhoomi-border text-xs font-medium text-bhoomi-dark">
            <span
              className={`w-2 h-2 rounded-full ${allConfirmed ? "bg-green-600" : "bg-amber-500 animate-pulse"}`}
            />
            <span>
              {t.allReviewedProgress}: {confirmedCount} / {totalRequiredGroups}
            </span>
          </div>

          <button
            onClick={() => setIsReturnModalOpen(true)}
            disabled={isLockedByOther || isSubmitting}
            className="px-3 py-1.5 text-xs font-semibold text-amber-800 bg-amber-50 hover:bg-amber-100 border border-amber-300 rounded transition-colors inline-flex items-center space-x-1"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>{t.btnReturnReprocess}</span>
          </button>

          <button
            onClick={handleSaveDraft}
            disabled={isLockedByOther || isSubmitting}
            className="px-3 py-1.5 text-xs font-semibold text-gray-700 bg-white hover:bg-gray-50 border border-gray-300 rounded transition-colors inline-flex items-center space-x-1"
          >
            <Save className="w-3.5 h-3.5" />
            <span>{t.btnSaveDraft}</span>
          </button>

          <button
            onClick={handleSubmitVerification}
            disabled={!allConfirmed || isLockedByOther || isSubmitting}
            title={!allConfirmed ? t.submitDisabledHint : ""}
            className={`px-4 py-1.5 text-xs font-bold text-white rounded transition-colors inline-flex items-center space-x-1 shadow-sm ${
              allConfirmed && !isLockedByOther
                ? "bg-bhoomi-primary hover:bg-bhoomi-dark"
                : "bg-gray-300 text-gray-500 cursor-not-allowed"
            }`}
          >
            <Send className="w-3.5 h-3.5" />
            <span>{t.btnSubmitVerification}</span>
          </button>
        </div>
      </header>

      {/* Main Workspace (Split Pane) */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left Pane: Interactive Leaflet Cadastral Viewer OR RTC Document Viewer */}
        <div className="w-1/2 border-r border-bhoomi-border bg-gray-200 flex flex-col relative">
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
              {/* Viewer Controls */}
              <div className="bg-white/95 backdrop-blur px-3 py-2 border-b border-gray-300 flex items-center justify-between text-xs z-10 shrink-0">
                <div className="flex items-center space-x-1">
                  <button
                    onClick={() => setZoom((z) => Math.max(50, z - 15))}
                    className="p-1 hover:bg-gray-100 rounded text-gray-700 border border-gray-200"
                    title={t.zoomOut}
                  >
                    <ZoomOut className="w-3.5 h-3.5" />
                  </button>
                  <span className="font-mono px-2 text-[11px] font-semibold text-gray-700">
                    {zoom}%
                  </span>
                  <button
                    onClick={() => setZoom((z) => Math.min(250, z + 15))}
                    className="p-1 hover:bg-gray-100 rounded text-gray-700 border border-gray-200"
                    title={t.zoomIn}
                  >
                    <ZoomIn className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => setZoom(100)}
                    className="px-2 py-1 text-[11px] font-medium hover:bg-gray-100 rounded text-gray-700 border border-gray-200"
                    title={t.fitScreen}
                  >
                    <Maximize2 className="w-3 h-3 inline mr-1" />
                    100%
                  </button>
                </div>

                {/* Page Navigation for Multi-page PDFs */}
                {workspace.page_count > 1 && (
                  <div className="flex items-center space-x-2">
                    <button
                      onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                      disabled={currentPage <= 1}
                      className="p-1 disabled:opacity-30 hover:bg-gray-100 rounded border border-gray-200"
                    >
                      <ChevronLeft className="w-3.5 h-3.5" />
                    </button>
                    <span className="font-medium text-[11px] text-gray-700">
                      {t.pageLabel} {currentPage} {t.ofLabel} {workspace.page_count}
                    </span>
                    <button
                      onClick={() => setCurrentPage((p) => Math.min(workspace.page_count, p + 1))}
                      disabled={currentPage >= workspace.page_count}
                      className="p-1 disabled:opacity-30 hover:bg-gray-100 rounded border border-gray-200"
                    >
                      <ChevronRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
              </div>

              {/* Document Canvas / Image Viewer */}
              <div className="flex-1 overflow-auto p-4 flex items-start justify-center">
                <div
                  className="relative shadow-md transition-all duration-150 bg-white"
                  style={{ width: `${zoom}%` }}
                >
                  {imageLoading && (
                    <div className="p-8 text-center text-xs text-gray-500 animate-pulse">
                      {t.loadingWorkspace || "Loading document page..."}
                    </div>
                  )}
                  {imageError && (
                    <div className="p-8 text-center text-xs text-red-500 font-medium">
                      {imageError}
                    </div>
                  )}
                  {pageImageUrl && !imageLoading && (
                    <img
                      src={pageImageUrl}
                      alt={`Document Page ${currentPage}`}
                      className="w-full h-auto object-contain block select-none"
                    />
                  )}

                  {/* Bounding Box Highlight Overlay */}
                  {bboxData && selectedField?.page_number === currentPage && (
                    <div
                      className="absolute border-2 border-red-500 bg-red-400/20 pointer-events-none rounded transition-all animate-pulse"
                      style={{
                        left: `${(bboxData[0][0] / 1200) * 100}%`,
                        top: `${(bboxData[0][1] / 800) * 100}%`,
                        width: `${((bboxData[1][0] - bboxData[0][0]) / 1200) * 100}%`,
                        height: `${((bboxData[2][1] - bboxData[1][1]) / 800) * 100}%`,
                      }}
                    />
                  )}
                </div>
              </div>
            </>
          )}
        </div>

        {/* Right Pane: Cadastral Verification OR RTC 6 Field Groups Verification Form */}
        <div className="w-1/2 overflow-y-auto p-6 space-y-6 bg-white">
          <div className="flex items-center justify-between pb-3 border-b border-gray-200">
            <div>
              <h3 className="text-base font-bold text-bhoomi-dark">
                {workspace.document_type === "CADASTRAL_MAP"
                  ? t.cadastralWorkspaceTitle
                  : workspace.document_type === "AGREEMENT_OF_SALE"
                  ? t.agreementWorkspaceTitle
                  : t.workspaceTitle}
              </h3>
              <p className="text-xs text-gray-500">
                {workspace.document_type === "CADASTRAL_MAP"
                  ? t.cadastralWorkspaceHelp
                  : workspace.document_type === "AGREEMENT_OF_SALE"
                  ? t.agreementWorkspaceHelp
                  : t.workspaceHelp}
              </p>
            </div>
            {isLockedByOther && (
              <span className="inline-flex items-center text-xs font-bold text-amber-700 bg-amber-50 px-2 py-1 rounded border border-amber-200">
                <Lock className="w-3.5 h-3.5 mr-1" />
                Read-Only (Claimed by {workspace.assigned_verifier_name})
              </span>
            )}
          </div>

          {workspace.document_type === "CADASTRAL_MAP" ? (
            <div className="space-y-5">
              {/* Cadastral Accuracy & Boundary Summary */}
              {workspace.cadastral_map && (
                <div className="p-3 bg-bhoomi-bg/50 border border-bhoomi-border text-xs space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2 font-semibold text-bhoomi-dark">
                    <span>
                      Boundary Status: {workspace.cadastral_map.boundary_extraction_status} ({parcelsList.length} Parcels)
                    </span>
                    <span className="font-mono">
                      OCR: {((workspace.cadastral_map.ocr_confidence || 0) * 100).toFixed(0)}% | Geometry:{" "}
                      {((workspace.cadastral_map.geometry_confidence || 0) * 100).toFixed(0)}% | Combined:{" "}
                      {((workspace.cadastral_map.overall_confidence || 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  {(workspace.cadastral_map.warnings || []).map((w, idx) => (
                    <div key={idx} className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 px-2 py-1 flex items-center space-x-1">
                      <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              {/* Map Jurisdiction Metadata Editor */}
              <div className="p-4 border border-gray-200 space-y-3">
                <div className="font-bold text-xs text-bhoomi-dark">Map Metadata & Scale</div>
                <div className="grid grid-cols-2 gap-2.5 text-xs">
                  <div>
                    <label className="block text-[11px] font-semibold text-gray-600 mb-0.5">District</label>
                    <input
                      type="text"
                      disabled={isLockedByOther}
                      value={cadastralMeta.district}
                      onChange={(e) => setCadastralMeta((m) => ({ ...m, district: e.target.value }))}
                      className="w-full p-1.5 border border-gray-300 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-gray-600 mb-0.5">{t.talukLabel}</label>
                    <input
                      type="text"
                      disabled={isLockedByOther}
                      value={cadastralMeta.taluk}
                      onChange={(e) => setCadastralMeta((m) => ({ ...m, taluk: e.target.value }))}
                      className="w-full p-1.5 border border-gray-300 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-gray-600 mb-0.5">{t.hobliLabel}</label>
                    <input
                      type="text"
                      disabled={isLockedByOther}
                      value={cadastralMeta.hobli}
                      onChange={(e) => setCadastralMeta((m) => ({ ...m, hobli: e.target.value }))}
                      className="w-full p-1.5 border border-gray-300 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-gray-600 mb-0.5">{t.villageLabel}</label>
                    <input
                      type="text"
                      disabled={isLockedByOther}
                      value={cadastralMeta.village}
                      onChange={(e) => setCadastralMeta((m) => ({ ...m, village: e.target.value }))}
                      className="w-full p-1.5 border border-gray-300 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-gray-600 mb-0.5">Scale</label>
                    <input
                      type="text"
                      disabled={isLockedByOther}
                      value={cadastralMeta.scale_text}
                      onChange={(e) => setCadastralMeta((m) => ({ ...m, scale_text: e.target.value }))}
                      className="w-full p-1.5 border border-gray-300 text-xs"
                    />
                  </div>
                  <div className="flex items-end pb-1.5">
                    <label className="inline-flex items-center space-x-1.5 text-xs font-semibold text-gray-700 cursor-pointer">
                      <input
                        type="checkbox"
                        disabled={isLockedByOther}
                        checked={cadastralMeta.north_arrow_detected}
                        onChange={(e) => setCadastralMeta((m) => ({ ...m, north_arrow_detected: e.target.checked }))}
                      />
                      <span>North Direction Detected</span>
                    </label>
                  </div>
                </div>
              </div>

              {/* Interactive Parcel List & Geometry Editor */}
              <div className="p-4 border border-gray-200 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-xs text-bhoomi-dark">
                    Extracted Parcels ({parcelsList.length})
                  </span>
                  {!isLockedByOther && (
                    <button
                      type="button"
                      onClick={handleAddManualParcel}
                      className="text-xs font-semibold text-bhoomi-primary hover:text-bhoomi-dark inline-flex items-center space-x-1"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Add Parcel</span>
                    </button>
                  )}
                </div>
                <div className="space-y-2 max-h-64 overflow-y-auto">
                  {parcelsList.map((p) => {
                    const isSel = selectedParcelIndex === p.parcel_index;
                    return (
                      <div
                        key={p.parcel_index}
                        onClick={() => setSelectedParcelIndex(p.parcel_index)}
                        className={`p-2.5 border text-xs cursor-pointer ${
                          isSel ? "border-bhoomi-primary bg-bhoomi-bg/40" : "border-gray-200 bg-white"
                        }`}
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="font-bold text-bhoomi-dark">
                            Parcel #{p.parcel_index}{" "}
                            {p.is_valid_geometry ? "• Valid Polygon" : "• Boundary Unverified"}
                          </span>
                          <span className="font-mono text-[11px] text-gray-600">
                            OCR {(p.ocr_confidence * 100).toFixed(0)}% | Geom {(p.geometry_confidence * 100).toFixed(0)}%
                          </span>
                        </div>
                        <div className="grid grid-cols-3 gap-2">
                          <input
                            type="text"
                            disabled={isLockedByOther}
                            placeholder={t.surveyNoLabel}
                            value={p.survey_number || ""}
                            onChange={(e) => handleParcelEdit(p.parcel_index, { survey_number: e.target.value })}
                            className="p-1.5 border border-gray-300 text-xs"
                          />
                          <input
                            type="text"
                            disabled={isLockedByOther}
                            placeholder={t.hissaNoLabel}
                            value={p.hissa_number || ""}
                            onChange={(e) => handleParcelEdit(p.parcel_index, { hissa_number: e.target.value })}
                            className="p-1.5 border border-gray-300 text-xs"
                          />
                          <input
                            type="text"
                            disabled={isLockedByOther}
                            placeholder="Area (e.g. 2A 15G)"
                            value={p.area_text || ""}
                            onChange={(e) => handleParcelEdit(p.parcel_index, { area_text: e.target.value })}
                            className="p-1.5 border border-gray-300 text-xs"
                          />
                        </div>
                        {p.validation_notes && (
                          <div className="text-[10px] text-gray-500 mt-1">{p.validation_notes}</div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* 6 Mandatory Cadastral Review Field Groups */}
              {[
                { key: "cadastral_location", label: "1. Jurisdiction / Location (ಜಿಲ್ಲೆ / ತಾಲ್ಲೂಕು / ಹೋಬಳಿ / ಗ್ರಾಮ)" },
                { key: "survey_numbers", label: "2. Survey & Hissa Numbers (ಸರ್ವೆ ಮತ್ತು ಹಿಸ್ಸಾ ಸಂಖ್ಯೆಗಳು)" },
                { key: "boundaries_geometry", label: "3. Parcel Boundaries & Geometry Validation (ಗಡಿ ರೇಖೆಗಳು)" },
                { key: "map_extent_area", label: "4. Parcel Area / Extent (ವಿಸ್ತೀರ್ಣ)" },
                { key: "geo_features", label: "5. Roads, Pathways & Water Bodies (ರಸ್ತೆ ಮತ್ತು ಜಲಮೂಲಗಳು)" },
                { key: "orientation_scale", label: "6. North Direction, Scale & Annotations (ದಿಕ್ಕು ಮತ್ತು ಪ್ರಮಾಣ)" },
              ].map((grp) => {
                const fieldObj = workspace.fields.find((f) => f.field_key === grp.key);
                const stateVal = formFields[grp.key] || { value: "", confirmed: false };
                return (
                  <div
                    key={grp.key}
                    className={`p-4 border transition-all ${
                      stateVal.confirmed ? "border-green-400 bg-green-50/20" : "border-gray-200 bg-white shadow-sm"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-2">
                      <span className="font-bold text-xs text-bhoomi-dark">{grp.label}</span>
                      <ConfidenceBadge field={fieldObj} threshold={0.50} />
                    </div>
                    <input
                      type="text"
                      disabled={isLockedByOther}
                      value={stateVal.value}
                      onChange={(e) => handleFieldChange(grp.key, e.target.value)}
                      className="w-full text-xs p-2 border border-gray-300 mb-3 focus:border-bhoomi-primary focus:outline-none"
                    />
                    <ConfirmationToggle
                      confirmed={stateVal.confirmed}
                      onToggle={() => toggleConfirm(grp.key)}
                      disabled={isLockedByOther}
                      t={t}
                    />
                  </div>
                );
              })}

              {/* RTC <-> Cadastral Map Integration & Comparison */}
              <div className="p-4 border border-bhoomi-border bg-bhoomi-bg/30 space-y-3">
                <div className="flex items-center space-x-2 font-bold text-xs text-bhoomi-dark">
                  <GitCompare className="w-4 h-4 text-bhoomi-primary" />
                  <span>{t.rtcComparisonTitle}</span>
                </div>
                <div className="flex items-center space-x-2">
                  <select
                    value={selectedRtcId}
                    onChange={(e) => setSelectedRtcId(e.target.value)}
                    className="flex-1 text-xs p-2 border border-gray-300 bg-white"
                  >
                    {rtcCandidates.length === 0 ? (
                      <option value="">No processed RTC documents available</option>
                    ) : (
                      rtcCandidates.map((c) => (
                        <option key={c.document_id} value={c.document_id}>
                          {c.original_filename} — Sy.{c.survey_number || "?"} ({c.village || "Unknown Village"})
                        </option>
                      ))
                    )}
                  </select>
                  <button
                    type="button"
                    disabled={!selectedRtcId || isComparing}
                    onClick={handleCompareWithRtc}
                    className="px-3 py-2 text-xs font-semibold bg-bhoomi-primary text-white hover:bg-bhoomi-dark disabled:opacity-50"
                  >
                    {isComparing ? "Comparing..." : t.compareWithRtcBtn}
                  </button>
                </div>

                {comparisonResult && (
                  <div className="p-3 bg-white border border-gray-200 text-xs space-y-1.5">
                    <div className="flex items-center justify-between font-bold">
                      <span>Match Status: {comparisonResult.match_status}</span>
                      <span className="font-mono">
                        Confidence: {(comparisonResult.match_confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                    <div className="text-[11px] text-gray-700">
                      RTC: Sy.{comparisonResult.rtc_summary?.survey_number || "?"} /{" "}
                      {comparisonResult.rtc_summary?.hissa_number || "—"} • Village:{" "}
                      {comparisonResult.rtc_summary?.village || "—"} • Extent:{" "}
                      {comparisonResult.rtc_summary?.total_acres ?? 0}A {comparisonResult.rtc_summary?.total_guntas ?? 0}G
                    </div>
                    {(comparisonResult.mismatches || []).map((m: string, idx: number) => (
                      <div key={idx} className="text-[11px] text-red-700 bg-red-50 border border-red-200 px-2 py-1">
                        Mismatch: {m}
                      </div>
                    ))}
                    {(comparisonResult.warnings || []).map((w: string, idx: number) => (
                      <div key={idx} className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 px-2 py-1">
                        Note: {w}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ) : workspace.document_type === "AGREEMENT_OF_SALE" ? (
            <div className="space-y-5">
              {/* Confidence & Land Record Association Summary */}
              {workspace.agreement_of_sale && (
                <div className="p-3 bg-bhoomi-bg/50 border border-bhoomi-border text-xs space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2 font-semibold text-bhoomi-dark">
                    <span>Agreement of Sale Extraction (14 Fields)</span>
                    <span className="font-mono">
                      Overall Confidence: {((workspace.agreement_of_sale.overall_confidence || 0) * 100).toFixed(0)}%
                    </span>
                  </div>
                  {workspace.agreement_of_sale.match_notes && (
                    <div
                      className={`text-[11px] px-2 py-1 border ${
                        workspace.agreement_of_sale.matched_rtc_record_id ||
                        workspace.agreement_of_sale.matched_cadastral_parcel_id
                          ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                          : "bg-white border-bhoomi-border text-gray-600"
                      }`}
                    >
                      Database Link: {workspace.agreement_of_sale.match_notes}
                    </div>
                  )}
                </div>
              )}

              {[
                {
                  category: "e-Stamp Details",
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
                  category: "Agreement Details",
                  items: [
                    { key: "agreement_type", label: "Agreement Type", placeholder: "e.g. Agreement of Sale" },
                    { key: "agreement_date", label: "Agreement Date", placeholder: "e.g. 16 November 2010" },
                  ],
                },
              ].map((section) => (
                <div key={section.category} className="space-y-2.5">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-bhoomi-secondary border-b border-bhoomi-border pb-1">
                    {section.category}
                  </h4>
                  {section.items.map((item) => {
                    const fMeta = workspace.fields.find((f) => f.field_key === item.key);
                    const state = formFields[item.key] || { value: "", confirmed: false };
                    return (
                      <div
                        key={item.key}
                        onFocus={() => setFocusedFieldKey(item.key)}
                        className={`p-3.5 border rounded transition-all ${
                          state.confirmed
                            ? "border-green-400 bg-green-50/20"
                            : "border-gray-200 bg-white shadow-sm"
                        }`}
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="font-bold text-xs text-bhoomi-dark">{item.label}</span>
                          <ConfidenceBadge field={fMeta} threshold={0.5} />
                        </div>
                        <div className="text-[11px] text-gray-500 mb-2 font-mono">
                          {t.originalOcrVal}: {fMeta?.extracted_value || "—"}
                        </div>
                        <input
                          type="text"
                          disabled={isLockedByOther}
                          placeholder={item.placeholder}
                          value={state.value}
                          onChange={(e) => handleFieldChange(item.key, e.target.value)}
                          className="w-full text-xs p-2 border border-gray-300 rounded mb-2 focus:border-bhoomi-primary focus:outline-none"
                        />
                        <ConfirmationToggle
                          confirmed={state.confirmed}
                          onToggle={() => toggleConfirm(item.key)}
                          disabled={isLockedByOther}
                          t={t}
                        />
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
          ) : (
            <>

          {/* Group 1: Survey and Hissa Number */}
          <div
            onFocus={() => setFocusedFieldKey("survey_hissa")}
            className={`p-4 border rounded transition-all ${
              formFields.survey_hissa?.confirmed
                ? "border-green-400 bg-green-50/20"
                : "border-gray-200 bg-white shadow-sm"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="font-bold text-xs text-bhoomi-dark">
                1. {t.surveyNoLabel} & {t.hissaNoLabel} (ಸರ್ವೆ ಮತ್ತು ಹಿಸ್ಸಾ ಸಂಖ್ಯೆ)
              </span>
              <ConfidenceBadge field={workspace.fields.find((f) => f.field_key === "survey_hissa")} />
            </div>

            <div className="text-[11px] text-gray-500 mb-2 font-mono">
              {t.originalOcrVal}: {workspace.fields.find((f) => f.field_key === "survey_hissa")?.extracted_value || "null"}
            </div>

            <div className="grid grid-cols-2 gap-3 mb-3">
              <div>
                <label className="block text-[11px] font-semibold text-gray-700 mb-1">
                  Normalized Value
                </label>
                <input
                  type="text"
                  disabled={isLockedByOther}
                  value={formFields.survey_hissa?.value || ""}
                  onChange={(e) => handleFieldChange("survey_hissa", e.target.value)}
                  className="w-full text-xs p-2 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
                />
              </div>
            </div>

            <ConfirmationToggle
              confirmed={formFields.survey_hissa?.confirmed || false}
              onToggle={() => toggleConfirm("survey_hissa")}
              disabled={isLockedByOther}
              t={t}
            />
          </div>

          {/* Group 2: Landowners (Child Table Support) */}
          <div
            onFocus={() => setFocusedFieldKey("landowners")}
            className={`p-4 border rounded transition-all ${
              formFields.landowners?.confirmed
                ? "border-green-400 bg-green-50/20"
                : "border-gray-200 bg-white shadow-sm"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="font-bold text-xs text-bhoomi-dark">
                2. {t.ownerNameLabel} (ಮಾಲೀಕರ ಹೆಸರುಗಳು)
              </span>
              <ConfidenceBadge field={workspace.fields.find((f) => f.field_key === "landowners")} />
            </div>

            <div className="space-y-2 mb-3">
              {landownersList.map((owner, idx) => (
                <div key={idx} className="flex items-center space-x-2">
                  <input
                    type="text"
                    disabled={isLockedByOther}
                    placeholder="Enter owner name"
                    value={owner.owner_name}
                    onChange={(e) => handleOwnerChange(idx, e.target.value)}
                    className="flex-1 text-xs p-2 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
                  />
                  {!isLockedByOther && landownersList.length > 1 && (
                    <button
                      onClick={() => handleRemoveOwner(idx)}
                      className="p-1.5 text-red-500 hover:bg-red-50 rounded"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              ))}

              {!isLockedByOther && (
                <button
                  onClick={handleAddOwner}
                  className="text-xs font-semibold text-bhoomi-primary hover:text-bhoomi-dark inline-flex items-center space-x-1 mt-1"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>{t.addOwner}</span>
                </button>
              )}
            </div>

            <ConfirmationToggle
              confirmed={formFields.landowners?.confirmed || false}
              onToggle={() => toggleConfirm("landowners")}
              disabled={isLockedByOther}
              t={t}
            />
          </div>

          {/* Group 3: Total Land Extent (Acres and Guntas) */}
          <div
            onFocus={() => setFocusedFieldKey("land_extent")}
            className={`p-4 border rounded transition-all ${
              formFields.land_extent?.confirmed
                ? "border-green-400 bg-green-50/20"
                : "border-gray-200 bg-white shadow-sm"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="font-bold text-xs text-bhoomi-dark">
                3. Total Land Extent (ಒಟ್ಟು ಜಮೀನಿನ ವಿಸ್ತೀರ್ಣ)
              </span>
              <ConfidenceBadge field={workspace.fields.find((f) => f.field_key === "land_extent")} />
            </div>

            <div className="text-[11px] text-gray-500 mb-2 font-mono">
              {t.originalOcrVal}: {workspace.fields.find((f) => f.field_key === "land_extent")?.extracted_value || "null"}
            </div>

            <div className="mb-3">
              <label className="block text-[11px] font-semibold text-gray-700 mb-1">
                Extent (Acres / Guntas)
              </label>
              <input
                type="text"
                disabled={isLockedByOther}
                value={formFields.land_extent?.value || ""}
                onChange={(e) => handleFieldChange("land_extent", e.target.value)}
                className="w-full text-xs p-2 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
              />
            </div>

            <ConfirmationToggle
              confirmed={formFields.land_extent?.confirmed || false}
              onToggle={() => toggleConfirm("land_extent")}
              disabled={isLockedByOther}
              t={t}
            />
          </div>

          {/* Group 4: Village / Hobli / Taluk */}
          <div
            onFocus={() => setFocusedFieldKey("location")}
            className={`p-4 border rounded transition-all ${
              formFields.location?.confirmed
                ? "border-green-400 bg-green-50/20"
                : "border-gray-200 bg-white shadow-sm"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="font-bold text-xs text-bhoomi-dark">
                4. Location (ಗ್ರಾಮ / ಹೋಬಳಿ / ತಾಲ್ಲೂಕು)
              </span>
              <ConfidenceBadge field={workspace.fields.find((f) => f.field_key === "location")} />
            </div>

            <div className="mb-3">
              <label className="block text-[11px] font-semibold text-gray-700 mb-1">
                Location Details
              </label>
              <input
                type="text"
                disabled={isLockedByOther}
                value={formFields.location?.value || ""}
                onChange={(e) => handleFieldChange("location", e.target.value)}
                className="w-full text-xs p-2 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
              />
            </div>

            <ConfirmationToggle
              confirmed={formFields.location?.confirmed || false}
              onToggle={() => toggleConfirm("location")}
              disabled={isLockedByOther}
              t={t}
            />
          </div>

          {/* Group 5: Mutation Number */}
          <div
            onFocus={() => setFocusedFieldKey("mutation_number")}
            className={`p-4 border rounded transition-all ${
              formFields.mutation_number?.confirmed
                ? "border-green-400 bg-green-50/20"
                : "border-gray-200 bg-white shadow-sm"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="font-bold text-xs text-bhoomi-dark">
                5. {t.mutationNoLabel} (ಮ್ಯುಟೇಶನ್ ಸಂಖ್ಯೆ)
              </span>
              <ConfidenceBadge field={workspace.fields.find((f) => f.field_key === "mutation_number")} />
            </div>

            <div className="mb-3">
              <label className="block text-[11px] font-semibold text-gray-700 mb-1">
                Mutation / MR Number (Optional, null if none)
              </label>
              <input
                type="text"
                disabled={isLockedByOther}
                placeholder="e.g. MR-45/2023 or leave empty"
                value={formFields.mutation_number?.value || ""}
                onChange={(e) => handleFieldChange("mutation_number", e.target.value)}
                className="w-full text-xs p-2 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
              />
            </div>

            <ConfirmationToggle
              confirmed={formFields.mutation_number?.confirmed || false}
              onToggle={() => toggleConfirm("mutation_number")}
              disabled={isLockedByOther}
              t={t}
            />
          </div>

          {/* Group 6: Crops (Child Table Support) */}
          <div
            onFocus={() => setFocusedFieldKey("crops")}
            className={`p-4 border rounded transition-all ${
              formFields.crops?.confirmed
                ? "border-green-400 bg-green-50/20"
                : "border-gray-200 bg-white shadow-sm"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="font-bold text-xs text-bhoomi-dark">
                6. {t.cropNameLabel} & Area (ಬೆಳೆಯ ಹೆಸರು & ವಿಸ್ತೀರ್ಣ)
              </span>
              <ConfidenceBadge field={workspace.fields.find((f) => f.field_key === "crops")} />
            </div>

            <div className="space-y-2 mb-3">
              {cropsList.map((crop, idx) => (
                <div key={idx} className="flex items-center space-x-2">
                  <input
                    type="text"
                    disabled={isLockedByOther}
                    placeholder="Crop name (e.g. Ragi, Paddy)"
                    value={crop.crop_name}
                    onChange={(e) => handleCropChange(idx, e.target.value)}
                    className="flex-1 text-xs p-2 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
                  />
                  <input
                    type="number"
                    disabled={isLockedByOther}
                    placeholder="Acres"
                    value={crop.cultivated_acres ?? ""}
                    onChange={(e) => handleCropChange(idx, crop.crop_name, e.target.value, undefined)}
                    className="w-20 text-xs p-2 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
                  />
                  <input
                    type="number"
                    disabled={isLockedByOther}
                    placeholder="Guntas"
                    value={crop.cultivated_guntas ?? ""}
                    onChange={(e) => handleCropChange(idx, crop.crop_name, undefined, e.target.value)}
                    className="w-20 text-xs p-2 border border-gray-300 rounded focus:border-bhoomi-primary focus:outline-none"
                  />
                  {!isLockedByOther && cropsList.length > 1 && (
                    <button
                      onClick={() => handleRemoveCrop(idx)}
                      className="p-1.5 text-red-500 hover:bg-red-50 rounded"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              ))}

              {!isLockedByOther && (
                <button
                  onClick={handleAddCrop}
                  className="text-xs font-semibold text-bhoomi-primary hover:text-bhoomi-dark inline-flex items-center space-x-1 mt-1"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>{t.addCrop}</span>
                </button>
              )}
            </div>

            <ConfirmationToggle
              confirmed={formFields.crops?.confirmed || false}
              onToggle={() => toggleConfirm("crops")}
              disabled={isLockedByOther}
              t={t}
            />
          </div>
            </>
          )}

          {/* Verification Audit History */}
          {workspace.verification_history.length > 0 && (
            <div className="pt-6 border-t border-gray-200">
              <h4 className="text-xs font-bold text-gray-600 uppercase tracking-wider mb-2 flex items-center space-x-1">
                <History className="w-3.5 h-3.5" />
                <span>Verification History</span>
              </h4>
              <div className="space-y-1.5 max-h-40 overflow-y-auto">
                {workspace.verification_history.map((h) => (
                  <div key={h.id} className="text-[11px] p-2 bg-gray-50 border border-gray-100 rounded">
                    <span className="font-semibold text-gray-800">{h.action}</span> by {h.verifier_name} at{" "}
                    {new Date(h.created_at).toLocaleTimeString()}
                    {h.remarks && <p className="text-gray-500 italic mt-0.5">Remarks: {h.remarks}</p>}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Return for Reprocessing Modal */}
      {isReturnModalOpen && (
        <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
          <div className="bg-white rounded max-w-md w-full p-6 shadow-xl border border-bhoomi-border">
            <h3 className="text-sm font-bold text-bhoomi-dark mb-2">
              {t.modalReturnTitle}
            </h3>
            <p className="text-xs text-gray-600 mb-4">
              {t.returnHelpText}
            </p>

            <textarea
              rows={3}
              placeholder={t.remarksPlaceholder}
              value={returnRemarks}
              onChange={(e) => setReturnRemarks(e.target.value)}
              className="w-full text-xs p-2 border border-gray-300 rounded mb-4 focus:border-bhoomi-primary focus:outline-none"
            />

            <div className="flex justify-end space-x-2">
              <button
                onClick={() => setIsReturnModalOpen(false)}
                className="px-3 py-1.5 text-xs font-medium text-gray-600 hover:bg-gray-100 rounded"
              >
                {t.btnCancel}
              </button>
              <button
                onClick={handleReturnSubmit}
                disabled={isSubmitting || !returnRemarks.trim()}
                className="px-4 py-1.5 text-xs font-bold text-white bg-amber-700 hover:bg-amber-800 rounded disabled:opacity-50"
              >
                {t.btnConfirmReturn}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

// Helper component for Confidence Badge
const ConfidenceBadge: React.FC<{ field?: DocumentFieldDetail; threshold?: number }> = ({
  field,
  threshold = 0.4,
}) => {
  if (!field) return null;
  const isLow = field.ocr_confidence < threshold || field.requires_human_review;

  return (
    <div className="flex items-center space-x-1.5">
      {isLow && (
        <span className="inline-flex items-center text-[10px] font-bold text-red-700 bg-red-100 px-1.5 py-0.5 rounded border border-red-200">
          <AlertTriangle className="w-3 h-3 mr-0.5" />
          &lt;{(threshold * 100).toFixed(0)}% Review
        </span>
      )}
      <span
        className={`font-mono text-[11px] px-1.5 py-0.2 rounded font-semibold ${
          !isLow ? "bg-green-100 text-green-800" : "bg-red-50 text-red-700"
        }`}
      >
        {(field.ocr_confidence * 100).toFixed(0)}%
      </span>
    </div>
  );
};

// Helper component for Confirmation Toggle
const ConfirmationToggle: React.FC<{
  confirmed: boolean;
  onToggle: () => void;
  disabled?: boolean;
  t: any;
}> = ({ confirmed, onToggle, disabled, t }) => {
  return (
    <div className="flex items-center justify-between pt-2 border-t border-gray-100">
      <span className="text-[11px] text-gray-500">
        {confirmed ? `✓ ${t.confirmedBadge}` : t.reviewPendingBadge}
      </span>
      <button
        type="button"
        disabled={disabled}
        onClick={onToggle}
        className={`text-xs font-semibold px-2.5 py-1 rounded transition-colors inline-flex items-center space-x-1 ${
          confirmed
            ? "bg-green-600 text-white hover:bg-green-700"
            : "bg-gray-100 text-gray-700 hover:bg-gray-200 border border-gray-300"
        }`}
      >
        <CheckCircle className="w-3.5 h-3.5" />
        <span>{confirmed ? t.confirmedBadge : t.btnConfirmReview}</span>
      </button>
    </div>
  );
};
