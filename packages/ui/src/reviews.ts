const FORM = "https://search.google.com/local/writereview?placeid=";

function placeId(area: string, place: string): string {
  const bytes = new DataView(new ArrayBuffer(20));
  bytes.setUint16(0, 0x0a12);
  bytes.setUint8(2, 0x09);
  bytes.setBigUint64(3, BigInt(area), true);
  bytes.setUint8(11, 0x11);
  bytes.setBigUint64(12, BigInt(place), true);
  return btoa(String.fromCharCode(...new Uint8Array(bytes.buffer)))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replaceAll("=", "");
}

export function directReviewUrl(text: string): string | null {
  let url: URL;
  try {
    url = new URL(text.trim());
  } catch {
    return null;
  }
  if (url.protocol !== "https:") return null;
  if (url.hostname === "g.page") {
    const code = /^\/r\/([\w-]+)(\/review)?\/?$/.exec(url.pathname)?.[1];
    return code ? `https://g.page/r/${code}/review` : null;
  }
  if (url.hostname === "search.google.com") {
    const id = url.searchParams.get("placeid");
    return url.pathname === "/local/writereview" && id ? FORM + encodeURIComponent(id) : null;
  }
  if (!/^(www\.|maps\.)?google\.com(\.pe)?$/.test(url.hostname)) return null;
  const found = /!1s(0x[0-9a-f]{1,16}):(0x[0-9a-f]{1,16})(?![0-9a-f])/i.exec(
    decodeURIComponent(url.pathname),
  );
  return found ? FORM + placeId(found[1]!, found[2]!) : null;
}
