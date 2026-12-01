import type { MetadataRoute } from "next";

/** Lets staff add the check-in desk to a phone's home screen. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "IIA Uganda Check-in",
    short_name: "IIA Check-in",
    description: "Event check-in for IIA Uganda staff.",
    start_url: "/staff/checkin",
    scope: "/",
    display: "standalone",
    background_color: "#ffffff",
    theme_color: "#0b3d6e",
    icons: [{ src: "/favicon.ico", sizes: "any", type: "image/x-icon" }],
  };
}
