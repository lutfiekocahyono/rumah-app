import { Linking, Platform } from "react-native";

/** Route to a place in the phone's maps app (Apple Maps on iPhone, Google Maps elsewhere). */
export const openDirections = (lat: number, lng: number, name: string) => {
  const google = `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;
  const url = Platform.OS === "ios" ? `http://maps.apple.com/?daddr=${lat},${lng}&q=${encodeURIComponent(name)}&dirflg=d` : google;
  Linking.openURL(url).catch(() => Linking.openURL(google));
};
