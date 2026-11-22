import React from "react";
import { View, Text, Pressable } from "react-native";
import Icon from "@react-native-vector-icons/ionicons";
import { colors, fontSize, spacing, radius, formatIDR } from "@/src/theme";
import type { Courier } from "@/src/api";
import { co } from "./styles";

function Group({ title, couriers, selected, onPick }: { title: string; couriers: Courier[]; selected: string; onPick: (code: string) => void }) {
  if (!couriers.length) return null;
  return (
    <>
      {title ? <Text style={[co.paySub, { fontWeight: "600", marginTop: spacing.sm }]}>{title}</Text> : null}
      {couriers.map((c) => (
        <Pressable key={c.code} testID={`co-courier-${c.code}`} onPress={() => onPick(c.code)}
          style={{ flexDirection: "row", alignItems: "center", gap: spacing.md, minHeight: 48 }}>
          <Icon name={selected === c.code ? "radio-button-on" : "radio-button-off"} size={20} color={selected === c.code ? colors.brandPrimary : colors.muted} />
          <View style={{ flex: 1 }}>
            <Text style={{ color: colors.onSurface, fontSize: fontSize.base }}>{c.name}</Text>
            {c.eta ? <Text style={co.paySub}>Estimasi {c.eta}</Text> : null}
          </View>
          <Text style={{ color: colors.onSurface, fontWeight: "600" }}>{c.cost ? formatIDR(c.cost) : "Gratis"}</Text>
        </Pressable>
      ))}
    </>
  );
}

/** Courier choices: store pickup/own couriers, then Biteship instant (Gojek, Grab, Lalamove) and regular couriers. */
export function CourierList({ couriers, selected, onPick }: { couriers: Courier[]; selected: string; onPick: (code: string) => void }) {
  const bs = couriers.filter((c) => c.source === "biteship");
  return (
    <>
      <Group title="" couriers={couriers.filter((c) => c.source !== "biteship")} selected={selected} onPick={onPick} />
      <Group title="Kurir instan (hari ini)" couriers={bs.filter((c) => c.instant)} selected={selected} onPick={onPick} />
      <Group title="Kurir reguler" couriers={bs.filter((c) => !c.instant)} selected={selected} onPick={onPick} />
      {bs.some((c) => c.test) ? (
        <View testID="co-ship-test" style={{ backgroundColor: colors.surfaceTertiary, borderRadius: radius.sm, padding: spacing.sm, marginTop: spacing.xs }}>
          <Text style={co.paySub}>Mode uji pengiriman: ongkir masih simulasi dan kurir tidak benar-benar dipesan.</Text>
        </View>
      ) : null}
    </>
  );
}
