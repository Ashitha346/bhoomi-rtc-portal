import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useLanguage } from "../i18n/LanguageContext";
import { Layers, ZoomIn, ZoomOut, Maximize2, SplitSquareHorizontal, Map as MapIcon } from "lucide-react";

export interface CadastralParcelItem {
  id?: string;
  parcel_index: number;
  survey_number: string | null;
  hissa_number: string | null;
  label_text?: string | null;
  area_text: string | null;
  area_acres: number | null;
  area_guntas: number | null;
  pixel_area?: number | null;
  perimeter_px?: number | null;
  geometry_geojson?: any;
  centroid?: [number, number] | null;
  bbox?: number[] | null;
  ocr_confidence: number;
  geometry_confidence: number;
  is_valid_geometry: boolean;
  validation_notes?: string | null;
  requires_human_review: boolean;
  is_verified: boolean;
  adjacent_features?: string[];
}

export interface CadastralMapData {
  id: string;
  document_id: string;
  district: string | null;
  taluk: string | null;
  hobli: string | null;
  village: string | null;
  scale_text: string | null;
  north_arrow_detected: boolean;
  north_orientation_deg: number | null;
  image_width: number | null;
  image_height: number | null;
  parcel_count: number;
  overall_confidence: number | null;
  ocr_confidence: number | null;
  geometry_confidence: number | null;
  boundary_extraction_status: string;
  geojson_feature_collection: any;
  roads: Array<{ name: string; point_geojson?: any; ocr_confidence?: number }>;
  water_bodies: Array<{ name: string; point_geojson?: any; ocr_confidence?: number }>;
  annotations: string[];
  warnings: string[];
  parcels: CadastralParcelItem[];
}

interface CadastralMapViewerProps {
  imageUrl: string | null;
  cadastralMap: CadastralMapData | null;
  selectedParcelIndex: number | null;
  matchedParcelIndex?: number | null;
  onSelectParcel?: (parcelIndex: number) => void;
}

export const CadastralMapViewer: React.FC<CadastralMapViewerProps> = ({
  imageUrl,
  cadastralMap,
  selectedParcelIndex,
  matchedParcelIndex = null,
  onSelectParcel,
}) => {
  const { t } = useLanguage();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const overlayLayerRef = useRef<L.ImageOverlay | null>(null);
  const parcelLayerRef = useRef<L.LayerGroup | null>(null);
  const labelLayerRef = useRef<L.LayerGroup | null>(null);
  const featureLayerRef = useRef<L.LayerGroup | null>(null);

  const [showOriginal, setShowOriginal] = useState(true);
  const [showParcels, setShowParcels] = useState(true);
  const [showLabels, setShowLabels] = useState(true);
  const [showFeatures, setShowFeatures] = useState(true);
  const [splitOriginal, setSplitOriginal] = useState(false);

  const imgW = cadastralMap?.image_width || 1400;
  const imgH = cadastralMap?.image_height || 1000;

  // Initialize Leaflet CRS.Simple map
  useEffect(() => {
    if (!containerRef.current) return;
    if (mapRef.current) {
      mapRef.current.remove();
      mapRef.current = null;
    }

    const bounds: L.LatLngBoundsExpression = [
      [0, 0],
      [imgH, imgW],
    ];
    const map = L.map(containerRef.current, {
      crs: L.CRS.Simple,
      minZoom: -3,
      maxZoom: 4,
      zoomSnap: 0.25,
      attributionControl: false,
      zoomControl: false,
    });

    parcelLayerRef.current = L.layerGroup().addTo(map);
    labelLayerRef.current = L.layerGroup().addTo(map);
    featureLayerRef.current = L.layerGroup().addTo(map);

    map.fitBounds(bounds);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [imgW, imgH, splitOriginal]);

  // Update original uploaded map image overlay
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (overlayLayerRef.current) {
      overlayLayerRef.current.remove();
      overlayLayerRef.current = null;
    }
    if (imageUrl && showOriginal) {
      const bounds: L.LatLngBoundsExpression = [
        [0, 0],
        [imgH, imgW],
      ];
      const overlay = L.imageOverlay(imageUrl, bounds, { opacity: showParcels ? 0.88 : 1.0 }).addTo(map);
      overlay.bringToBack();
      overlayLayerRef.current = overlay;
    }
  }, [imageUrl, showOriginal, showParcels, imgW, imgH, splitOriginal]);

  // Update GeoJSON parcel polygons, survey labels, and road/water annotations
  useEffect(() => {
    const map = mapRef.current;
    const pGroup = parcelLayerRef.current;
    const lGroup = labelLayerRef.current;
    const fGroup = featureLayerRef.current;
    if (!map || !pGroup || !lGroup || !fGroup) return;

    pGroup.clearLayers();
    lGroup.clearLayers();
    fGroup.clearLayers();

    if (!cadastralMap) return;

    if (showParcels) {
      cadastralMap.parcels.forEach((p) => {
        if (!p.geometry_geojson) return;
        const isMatched = matchedParcelIndex !== null && p.parcel_index === matchedParcelIndex;
        const isSelected = selectedParcelIndex !== null && p.parcel_index === selectedParcelIndex;
        const isAttention = p.requires_human_review || !p.is_valid_geometry || p.geometry_confidence < 0.5;

        const color = isMatched
          ? "#0284c7"
          : isSelected
          ? "#1d4ed8"
          : p.is_verified
          ? "#15803d"
          : isAttention
          ? "#d97706"
          : "#597445";

        const feature: GeoJSON.Feature = {
          type: "Feature",
          geometry: p.geometry_geojson,
          properties: { parcel_index: p.parcel_index },
        };

        const layer = L.geoJSON(feature, {
          style: {
            color,
            weight: isMatched || isSelected ? 3.5 : 2,
            dashArray: !p.is_valid_geometry ? "6 4" : undefined,
            fillColor: color,
            fillOpacity: isMatched ? 0.35 : isSelected ? 0.28 : 0.14,
          },
        });

        const title = p.survey_number
          ? `Sy. ${p.survey_number}${p.hissa_number ? "/" + p.hissa_number : ""}`
          : `Parcel #${p.parcel_index}`;
        const tooltipHtml = `<div class="text-xs font-sans">
          <strong>${title}</strong>${p.area_text ? ` • ${p.area_text}` : ""}<br/>
          OCR: ${(p.ocr_confidence * 100).toFixed(0)}% | Geom: ${(p.geometry_confidence * 100).toFixed(0)}%
          ${isMatched ? "<br/><b>Matched with RTC</b>" : ""}
        </div>`;
        layer.bindTooltip(tooltipHtml, { sticky: true });
        layer.on("click", () => {
          onSelectParcel?.(p.parcel_index);
        });
        layer.addTo(pGroup);
      });
    }

    if (showLabels) {
      cadastralMap.parcels.forEach((p) => {
        if (!p.centroid) return;
        const [cx, cy] = p.centroid;
        const lat = imgH - cy;
        const lng = cx;
        const txt = p.survey_number
          ? `${p.survey_number}${p.hissa_number ? "/" + p.hissa_number : ""}`
          : `#${p.parcel_index}`;
        const isSelected = selectedParcelIndex === p.parcel_index;
        const isMatched = matchedParcelIndex === p.parcel_index;

        const icon = L.divIcon({
          className: "",
          html: `<div style="background:${
            isMatched ? "#0284c7" : isSelected ? "#1d4ed8" : "rgba(255,255,255,0.92)"
          };color:${
            isMatched || isSelected ? "#fff" : "#1f2937"
          };border:1px solid #597445;padding:1px 5px;font-size:11px;font-weight:700;white-space:nowrap;transform:translate(-50%,-50%);">${txt}</div>`,
        });
        const marker = L.marker([lat, lng], { icon });
        marker.on("click", () => onSelectParcel?.(p.parcel_index));
        marker.addTo(lGroup);
      });
    }

    if (showFeatures) {
      const addFeatureBadge = (name: string, coords: [number, number], bg: string, tag: string) => {
        const [lng, lat] = coords;
        const icon = L.divIcon({
          className: "",
          html: `<div style="background:${bg};color:#fff;padding:1px 5px;font-size:10px;font-weight:600;border:1px solid #1f2937;white-space:nowrap;transform:translate(-50%,-50%);">${tag}: ${name}</div>`,
        });
        L.marker([lat, lng], { icon }).addTo(fGroup);
      };
      (cadastralMap.roads || []).forEach((r) => {
        if (r.point_geojson?.coordinates) {
          addFeatureBadge(r.name, r.point_geojson.coordinates, "#4b5563", "Road");
        }
      });
      (cadastralMap.water_bodies || []).forEach((w) => {
        if (w.point_geojson?.coordinates) {
          addFeatureBadge(w.name, w.point_geojson.coordinates, "#0369a1", "Water");
        }
      });
    }
  }, [cadastralMap, showParcels, showLabels, showFeatures, selectedParcelIndex, matchedParcelIndex, imgH, onSelectParcel, splitOriginal]);

  const handleFit = () => {
    mapRef.current?.fitBounds([
      [0, 0],
      [imgH, imgW],
    ]);
  };

  return (
    <div className="flex flex-col h-full bg-gray-100">
      {/* Map Layer & Zoom Toolbar */}
      <div className="bg-white border-b border-gray-300 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs shrink-0">
        <div className="flex items-center space-x-1">
          <button
            type="button"
            onClick={() => mapRef.current?.zoomOut()}
            className="p-1 hover:bg-gray-100 border border-gray-300 text-gray-700"
            title={t.zoomOut}
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => mapRef.current?.zoomIn()}
            className="p-1 hover:bg-gray-100 border border-gray-300 text-gray-700"
            title={t.zoomIn}
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={handleFit}
            className="px-2 py-1 text-[11px] font-semibold hover:bg-gray-100 border border-gray-300 text-gray-700 inline-flex items-center space-x-1"
            title={t.fitScreen}
          >
            <Maximize2 className="w-3 h-3" />
            <span>Fit</span>
          </button>
          <button
            type="button"
            onClick={() => setSplitOriginal((s) => !s)}
            className={`px-2 py-1 text-[11px] font-semibold border inline-flex items-center space-x-1 ${
              splitOriginal
                ? "bg-bhoomi-primary text-white border-bhoomi-dark"
                : "bg-white text-gray-700 border-gray-300 hover:bg-gray-50"
            }`}
          >
            {splitOriginal ? <MapIcon className="w-3 h-3" /> : <SplitSquareHorizontal className="w-3 h-3" />}
            <span>{splitOriginal ? t.viewOverlayMode : t.viewSplitMode}</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="inline-flex items-center text-gray-500 font-semibold">
            <Layers className="w-3 h-3 mr-1" />
          </span>
          <label className="inline-flex items-center space-x-1 cursor-pointer">
            <input type="checkbox" checked={showOriginal} onChange={(e) => setShowOriginal(e.target.checked)} />
            <span>{t.layerOriginalMap}</span>
          </label>
          <label className="inline-flex items-center space-x-1 cursor-pointer">
            <input type="checkbox" checked={showParcels} onChange={(e) => setShowParcels(e.target.checked)} />
            <span>{t.layerParcels}</span>
          </label>
          <label className="inline-flex items-center space-x-1 cursor-pointer">
            <input type="checkbox" checked={showLabels} onChange={(e) => setShowLabels(e.target.checked)} />
            <span>{t.layerLabels}</span>
          </label>
          <label className="inline-flex items-center space-x-1 cursor-pointer">
            <input type="checkbox" checked={showFeatures} onChange={(e) => setShowFeatures(e.target.checked)} />
            <span>{t.layerFeatures}</span>
          </label>
        </div>
      </div>

      {/* Interactive Leaflet Map + Optional Side-by-Side Original Map */}
      <div className={`flex-1 min-h-0 flex ${splitOriginal ? "divide-x divide-gray-300" : ""}`}>
        {splitOriginal && (
          <div className="w-1/2 overflow-auto bg-gray-200 p-2 flex items-center justify-center">
            {imageUrl ? (
              <img src={imageUrl} alt="Original Cadastral Map" className="max-w-full max-h-full object-contain bg-white border border-gray-300" />
            ) : (
              <span className="text-xs text-gray-500">Loading map image...</span>
            )}
          </div>
        )}
        <div className={`${splitOriginal ? "w-1/2" : "w-full"} relative h-full min-h-[380px]`}>
          <div ref={containerRef} className="w-full h-full bg-bhoomi-bg/40" />
        </div>
      </div>
    </div>
  );
};
