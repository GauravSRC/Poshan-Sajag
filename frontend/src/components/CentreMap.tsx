// Leaflet map of centres (office screens only, lazy chunk). Marker colour = worst open signal at the centre.
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import type { CentreRow } from "../lib/api/types";

export const centreColour = (c: CentreRow): string =>
  c.open_sam > 0 && c.escalations_open > 0 ? "#d03b3b" : c.heaping_flag || (c.dq_score ?? 100) < 85 ? "#6b7280" : c.overdue > 3 ? "#ec835a" : c.open_sam > 0 ? "#fab219" : "#0ca30c";

export function CentreMap({ centres, height = 320 }: { centres: CentreRow[]; height?: number }) {
  const el = useRef<HTMLDivElement>(null);
  const nav = useNavigate();
  useEffect(() => {
    if (!el.current || !centres.length) return;
    const map = L.map(el.current, { scrollWheelZoom: false, attributionControl: true });
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 16, attribution: "© OpenStreetMap contributors",
    }).addTo(map);
    const pts: L.LatLngExpression[] = [];
    for (const c of centres) {
      const ll: L.LatLngExpression = [c.lat, c.lon];
      pts.push(ll);
      const m = L.circleMarker(ll, { radius: 8 + Math.min(10, c.open_sam * 2), color: "#0d366b", weight: 1.5, fillColor: centreColour(c), fillOpacity: 0.9 })
        .addTo(map)
        .bindTooltip(`${c.awc} · ${c.village} — SAM ${c.open_sam} · overdue ${c.overdue} · DQ ${c.dq_score ?? "—"}%`);
      m.on("click", () => nav(`/awc/${c.awc}`));
    }
    map.fitBounds(L.latLngBounds(pts), { padding: [24, 24] });
    return () => { map.remove(); };
  }, [centres, nav]);
  return <div ref={el} style={{ height }} className="z-0 w-full overflow-hidden rounded-2xl ring-1 ring-slate-200" role="region" aria-label="map of centres" />;
}
