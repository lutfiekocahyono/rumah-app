import { Platform } from "react-native";
import * as Location from "expo-location";

export type LocPerm = { granted: boolean; canAskAgain: boolean };

const gps = (opts: PositionOptions) =>
  new Promise<LocPerm>((resolve) => {
    navigator.geolocation.getCurrentPosition(
      () => resolve({ granted: true, canAskAgain: true }),
      // only PERMISSION_DENIED means "no"; timeout / no fix still means the browser allowed us
      (e) => resolve(e.code === 1 ? { granted: false, canAskAgain: false } : { granted: true, canAskAgain: true }),
      opts,
    );
  });

/** Location permission that also works in browsers without the Permissions API
 *  (iPhone in-app browsers like WhatsApp/Instagram, older Safari), where expo-location throws. */
export async function locationPermission(request: boolean): Promise<LocPerm> {
  if (Platform.OS !== "web") {
    let p = await Location.getForegroundPermissionsAsync();
    if (!p.granted && request && p.canAskAgain) p = await Location.requestForegroundPermissionsAsync();
    return { granted: p.granted, canAskAgain: p.canAskAgain };
  }
  if (typeof navigator === "undefined" || !navigator.geolocation) return { granted: false, canAskAgain: false };
  try {
    const st = (await navigator.permissions?.query({ name: "geolocation" as PermissionName }))?.state;
    if (st === "granted") return { granted: true, canAskAgain: true };
    if (st === "denied" && !request) return { granted: false, canAskAgain: false };
  } catch { /* no Permissions API: ask the browser directly */ }
  if (!request) return { granted: false, canAskAgain: true };
  return gps({ enableHighAccuracy: false, timeout: 20000, maximumAge: 600000 });
}

/** In-app browser of WhatsApp / Instagram / Facebook / Line etc. on iPhone often blocks location for sites. */
export const isInAppBrowser = () =>
  Platform.OS === "web" && typeof navigator !== "undefined" &&
  /FBAN|FBAV|Instagram|WhatsApp|Line\/|Twitter|TikTok|; wv\)/i.test(navigator.userAgent || "");
export const isIOSWeb = () =>
  Platform.OS === "web" && typeof navigator !== "undefined" && /iPhone|iPad|iPod/i.test(navigator.userAgent || "");
