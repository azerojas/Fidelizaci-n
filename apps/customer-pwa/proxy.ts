import { secureHeaders } from "@fidelizacion/ui/server";
import type { NextRequest } from "next/server";

export const proxy = (request: NextRequest) => secureHeaders(request, false);

export const config = {
  matcher: ["/((?!api/|_next/static|_next/image|icon|sw.js|manifest.webmanifest).*)"],
};
