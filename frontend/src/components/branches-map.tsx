import React, { useMemo } from "react";
import { StyleSheet } from "react-native";

import { colors, radius } from "@/src/theme";
import { MapFrame } from "@/src/components/map-frame";

export type MapBranch = { store_id: string; name: string; lat: number; lng: number; label: string; current: boolean };

const esc = (t: string) => t.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));

const html = (branches: MapBranch[], buyer: { lat: number; lng: number } | null, brand: string) => `<!DOCTYPE html><html><head>
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1"/>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>html,body,#m{margin:0;height:100%;width:100%}.lbl{background:#fff;border:1px solid ${brand};color:#111;font:600 11px sans-serif;padding:1px 4px;border-radius:4px;box-shadow:none}.lbl.cur{background:${brand};color:#fff}</style>
</head><body><div id="m"></div><script>
function send(o){var s=JSON.stringify(o);if(window.ReactNativeWebView)window.ReactNativeWebView.postMessage(s);else parent.postMessage({__pgsmap:s},"*");}
var map=L.map("m",{zoomControl:false,attributionControl:true,scrollWheelZoom:false});
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:19,attribution:"&copy; OpenStreetMap"}).addTo(map);
var pts=[];
${branches.map((b, i) => `(function(){var m=L.circleMarker([${b.lat},${b.lng}],{radius:${b.current ? 9 : 7},color:"${brand}",weight:2,fillColor:"${b.current ? brand : "#fff"}",fillOpacity:1}).addTo(map);
m.bindTooltip("${esc(b.label)}",{permanent:true,direction:"${i % 2 ? "bottom" : "top"}",offset:[0,${i % 2 ? 8 : -8}],className:"lbl${b.current ? " cur" : ""}"});
m.on("click",function(){send({type:"branch",store_id:"${b.store_id}"});});pts.push([${b.lat},${b.lng}]);})();`).join("\n")}
${buyer ? `L.circleMarker([${buyer.lat},${buyer.lng}],{radius:6,color:"#2563EB",weight:2,fillColor:"#2563EB",fillOpacity:0.9}).addTo(map).bindTooltip("Anda",{permanent:true,direction:"left",offset:[-6,0],className:"lbl"});pts.push([${buyer.lat},${buyer.lng}]);` : ""}
if(pts.length>1)map.fitBounds(pts,{padding:[28,28]});else if(pts.length)map.setView(pts[0],13);else map.setView([-7.45,112.7],9);
</script></body></html>`;

/** Small read-only map with a pin for every branch (and the buyer, when known). Tapping a pin reports the branch. */
export function BranchesMap({ branches, buyer, onPick }: { branches: MapBranch[]; buyer: { lat: number; lng: number } | null; onPick?: (storeId: string) => void }) {
  const key = JSON.stringify([branches, buyer]);
  const page = useMemo(() => html(branches, buyer, colors.brandPrimary), [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <MapFrame key={key} html={page} cmd={null} testID="pd-branch-map" style={styles.map}
      onMessage={(d) => { try { const o = JSON.parse(d); if (o.type === "branch") onPick?.(o.store_id); } catch {} }} />
  );
}

const styles = StyleSheet.create({
  map: { height: 180, borderRadius: radius.md, overflow: "hidden", borderWidth: StyleSheet.hairlineWidth, borderColor: colors.border },
});
