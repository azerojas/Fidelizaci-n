export interface Place {
  latitude: number;
  longitude: number;
}

const PATTERN = /(-?\d{1,2}\.\d{3,})\s*,\s*(-?\d{1,3}\.\d{3,})/;

export function parsePlace(text: string): Place | null {
  const found = PATTERN.exec(text);
  if (!found) return null;
  const [latitude, longitude] = [Number(found[1]), Number(found[2])];
  return Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 ? { latitude, longitude } : null;
}

export const currentPlace = () =>
  new Promise<Place & { accuracy: number }>((resolve, reject) => {
    if (!("geolocation" in navigator)) return reject(new Error("geolocation"));
    navigator.geolocation.getCurrentPosition(
      ({ coords }) =>
        resolve({
          latitude: coords.latitude,
          longitude: coords.longitude,
          accuracy: Math.round(coords.accuracy),
        }),
      reject,
      { enableHighAccuracy: true, timeout: 15_000 },
    );
  });

export const mapLink = ({ latitude, longitude }: Place) =>
  `https://www.google.com/maps?q=${latitude},${longitude}`;
