/**
 * Leaflet parcel maps. GeoJSON positions are [lon, lat]; Leaflet uses [lat, lon].
 *  - ParcelMap: read-only display of one or more parcel boundaries.
 *  - ParcelDrawMap: click to place vertices, then "Close polygon" to produce a GeoJSON Polygon.
 */
import React, { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import type { GeoJSONPolygon } from '../../services/api/tokenestate';

const TILE_URL = import.meta.env.VITE_MAP_TILE_URL || 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png';
const ATTRIBUTION = '&copy; OpenStreetMap contributors';
const DEFAULT_CENTER: L.LatLngExpression = [18.5204, 73.8567]; // Pune

const toLatLngs = (poly: GeoJSONPolygon): L.LatLngExpression[] => poly.coordinates[0].map(([lon, lat]) => [lat, lon] as [number, number]);

function useLeaflet(ref: React.RefObject<HTMLDivElement | null>, center?: L.LatLngExpression, zoom = 16) {
  const mapRef = useRef<L.Map | null>(null);
  useEffect(() => {
    if (!ref.current || mapRef.current) return;
    const map = L.map(ref.current, { scrollWheelZoom: false }).setView(center || DEFAULT_CENTER, zoom);
    L.tileLayer(TILE_URL, { attribution: ATTRIBUTION, maxZoom: 20 }).addTo(map);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return mapRef;
}

export const ParcelMap: React.FC<{
  parcels: Array<{ id: string; boundary: GeoJSONPolygon; label?: string; highlight?: boolean }>;
  height?: number;
  onSelect?: (id: string) => void;
}> = ({ parcels, height = 320, onSelect }) => {
  const ref = useRef<HTMLDivElement>(null);
  const mapRef = useLeaflet(ref);
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const group = L.featureGroup();
    parcels.forEach((p) => {
      const layer = L.polygon(toLatLngs(p.boundary), {
        color: p.highlight ? '#2563eb' : '#64748b',
        weight: p.highlight ? 3 : 1.5,
        fillOpacity: p.highlight ? 0.25 : 0.1,
      });
      if (p.label) layer.bindTooltip(p.label);
      if (onSelect) layer.on('click', () => onSelect(p.id));
      group.addLayer(layer);
    });
    group.addTo(map);
    if (parcels.length) map.fitBounds(group.getBounds(), { padding: [24, 24], maxZoom: 19 });
    return () => {
      group.remove();
    };
  }, [parcels, mapRef, onSelect]);
  return <div ref={ref} style={{ height }} className="w-full rounded-xl border border-slate-200 z-0" />;
};

export const ParcelDrawMap: React.FC<{
  value: GeoJSONPolygon | null;
  onChange: (poly: GeoJSONPolygon | null) => void;
  center?: [number, number];
  height?: number;
}> = ({ value, onChange, center, height = 360 }) => {
  const ref = useRef<HTMLDivElement>(null);
  const mapRef = useLeaflet(ref, center);
  const [points, setPoints] = useState<L.LatLng[]>([]);
  const drawn = useRef<L.Layer | null>(null);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const onClick = (e: L.LeafletMouseEvent) => {
      if (value) return; // finished polygon: clear first
      setPoints((prev) => [...prev, e.latlng]);
    };
    map.on('click', onClick);
    return () => {
      map.off('click', onClick);
    };
  }, [mapRef, value]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    drawn.current?.remove();
    if (value) {
      drawn.current = L.polygon(toLatLngs(value), { color: '#2563eb', weight: 3, fillOpacity: 0.2 }).addTo(map);
    } else if (points.length) {
      const g = L.featureGroup([L.polyline(points, { color: '#2563eb', dashArray: '4 4' }), ...points.map((p) => L.circleMarker(p, { radius: 4, color: '#2563eb' }))]);
      drawn.current = g.addTo(map);
    } else {
      drawn.current = null;
    }
  }, [points, value, mapRef]);

  useEffect(() => {
    if (center && mapRef.current) mapRef.current.setView(center, 17);
  }, [center?.[0], center?.[1]]); // eslint-disable-line react-hooks/exhaustive-deps

  const close = () => {
    if (points.length < 3) return;
    const ring = points.map((p) => [Number(p.lng.toFixed(7)), Number(p.lat.toFixed(7))]);
    ring.push(ring[0]);
    onChange({ type: 'Polygon', coordinates: [ring] });
    setPoints([]);
  };

  return (
    <div className="space-y-2">
      <div ref={ref} style={{ height }} className="w-full rounded-xl border border-slate-200 z-0 cursor-crosshair" />
      <div className="flex items-center gap-2 text-xs">
        {value ? (
          <>
            <span className="text-emerald-700 font-medium">Boundary captured ({value.coordinates[0].length - 1} vertices)</span>
            <button type="button" className="text-slate-600 underline" onClick={() => onChange(null)}>
              Redraw
            </button>
          </>
        ) : (
          <>
            <span className="text-slate-500">Click the map to place the parcel corners ({points.length} placed).</span>
            <button type="button" className="text-blue-700 underline disabled:text-slate-300" disabled={points.length < 3} onClick={close}>
              Close polygon
            </button>
            <button type="button" className="text-slate-600 underline disabled:text-slate-300" disabled={!points.length} onClick={() => setPoints((p) => p.slice(0, -1))}>
              Undo
            </button>
          </>
        )}
      </div>
    </div>
  );
};
