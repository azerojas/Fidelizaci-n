import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Mis tarjetas",
    short_name: "Mis tarjetas",
    lang: "es-PE",
    start_url: "/",
    display: "standalone",
    background_color: "#14253f",
    theme_color: "#14253f",
    icons: [
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
