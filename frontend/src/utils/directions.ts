import { Linking, Platform } from "react-native";

/** Route to a place in the phone's maps app (Apple Maps on iPhone, Google Maps elsewhere). */
export const openDirections = (lat: number, lng: number, name: string) => {
  const google = `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;
  const url = Platform.OS === "ios" ? `http://maps.apple.com/?daddr=${lat},${lng}&q=${encodeURIComponent(name)}&dirflg=d` : google;
  Linking.openURL(url).catch(() => Linking.openURL(google));
};

/** Route to a place found by its address text (for branches without a map pin). */
export const openDirectionsByAddress = (address: string) => {
  const q = encodeURIComponent(address);
  const google = `https://www.google.com/maps/dir/?api=1&destination=${q}`;
  const url = Platform.OS === "ios" ? `http://maps.apple.com/?daddr=${q}&dirflg=d` : google;
  Linking.openURL(url).catch(() => Linking.openURL(google));
};
