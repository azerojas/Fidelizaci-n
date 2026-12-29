"use client";
import { usePolling, useLoad } from "@fidelizacion/ui";
import { useEffect } from "react";
import { api, type Profile } from "./api";

const EVERY = 3 * 60_000;
const VAGUE_METERS = 200;

export type Shared = "sent" | "vague" | "blocked";

export async function sharePosition(): Promise<Shared> {
  if (!("geolocation" in navigator)) return "blocked";
  const coords = await new Promise<GeolocationCoordinates | null>((resolve) =>
    navigator.geolocation.getCurrentPosition(
      (found) => resolve(found.coords),
      () => resolve(null),
      { enableHighAccuracy: true, timeout: 15_000, maximumAge: 60_000 },
    ),
  );
  if (!coords) return "blocked";
  if (coords.accuracy > VAGUE_METERS) return "vague";
  await api.put("/me/location", { latitude: coords.latitude, longitude: coords.longitude });
  return "sent";
}

export function NearReporter() {
  const { data } = useLoad(() => api.get<Profile>("/me"));
  const active = data?.businesses.some((item) => item.marketing && item.location) ?? false;
  const report = () => void sharePosition().catch(() => undefined);
  useEffect(() => {
    if (active) report();
  }, [active]);
  usePolling(report, active ? EVERY : null);
  return null;
}
