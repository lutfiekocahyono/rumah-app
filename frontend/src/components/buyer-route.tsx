import React, { useMemo } from "react";
import { View, Text, StyleSheet, Pressable } from "react-native";
import Icon from "@react-native-vector-icons/ionicons";

import { colors, fontSize, radius, spacing } from "@/src/theme";
import type { Order } from "@/src/api";
import { MapFrame } from "@/src/components/map-frame";
import { openRoute } from "@/src/utils/directions";

type Pt = { lat: number; lng: number };

// Read-only Leaflet map: buyer pin (orange) + branch (blue), zoomed to fit both.
const html = (buyer: Pt, store: Pt | null) => `<!DOCTYPE html><html><head>
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1"/>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>html,body,#m{margin:0;height:100%;width:100%}</style></head><body><div id="m"></div><script>
var b=${JSON.stringify(buyer)},s=${JSON.stringify(store)};
var map=L.map("m",{zoomControl:false,attributionControl:false,dragging:false,scrollWheelZoom:false,doubleClickZoom:false,touchZoom:false});
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:19}).addTo(map);
L.circleMarker([b.lat,b.lng],{radius:9,color:"#fff",weight:3,fillColor:"#F97316",fillOpacity:1}).addTo(map).bindTooltip("Pembeli",{permanent:true,direction:"top",offset:[0,-8]});
if(s){L.circleMarker([s.lat,s.lng],{radius:8,color:"#fff",weight:3,fillColor:"#2563EB",fillOpacity:1}).addTo(map).bindTooltip("Toko",{permanent:true,direction:"top",offset:[0,-8]});
map.fitBounds([[b.lat,b.lng],[s.lat,s.lng]],{padding:[36,36],maxZoom:16});}else map.setView([b.lat,b.lng],16);
</script></body></html>`;

/** Seller order: buyer's address pin on a mini map + one-tap "Buka rute" from the branch to the buyer (for store couriers). */
export function BuyerRouteCard({ order }: { order: Order }) {
  const sh = order.shipping as Record<string, any>;
  const buyer: Pt | null = sh.lat != null && sh.lng != null ? { lat: Number(sh.lat), lng: Number(sh.lng) } : null;
  const store = order.store_point ? { lat: order.store_point.lat, lng: order.store_point.lng } : null;
  const page = useMemo(() => (buyer ? html(buyer, store) : ""), [buyer?.lat, buyer?.lng, store?.lat, store?.lng]); // eslint-disable-line react-hooks/exhaustive-deps
  const address = [sh.address, sh.city].filter(Boolean).join(", ");

  return (
    <View style={{ gap: spacing.sm }} testID="so-buyer-route">
      {buyer ? (
        <MapFrame html={page} cmd={null} onMessage={() => {}} style={styles.map} testID="so-buyer-map" />
      ) : (
        <Text style={styles.muted} testID="so-no-pin">Pembeli tidak menyimpan pin peta — rute dicari dari alamat.</Text>
      )}
      <Pressable testID="so-open-route" style={styles.btn} onPress={() => openRoute(store, buyer ?? address)}>
        <Icon name="navigate" size={16} color={colors.onBrandPrimary} />
        <Text style={styles.btnText}>Buka rute</Text>
      </Pressable>
      <Text style={styles.muted}>
        Dari {order.store_point?.name || "toko"}{order.store_point && !order.store_point.exact ? " (perkiraan tengah kota — pasang pin di Tampilan Toko)" : ""} ke alamat pembeli, langsung di Google Maps / Apple Maps.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  map: { height: 180, borderRadius: radius.md, overflow: "hidden", backgroundColor: colors.surfaceTertiary },
  btn: { flexDirection: "row", gap: spacing.sm, alignItems: "center", justifyContent: "center", backgroundColor: colors.brandPrimary, borderRadius: radius.pill, minHeight: 48 },
  btnText: { color: colors.onBrandPrimary, fontWeight: "600", fontSize: fontSize.base },
  muted: { fontSize: 12, color: colors.muted },
});
