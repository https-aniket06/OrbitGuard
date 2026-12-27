/**
 * Centralized visual tuning config for the stylized OrbitGuard 3D globe.
 * Adjust brightness, saturation, tint, city light strength, rim lighting,
 * warm limb flare, shadow depth, and geodesic mesh opacity in one place.
 */

export const GLOBE_STYLE_PRESETS = {
  subtle: {
    id: "subtle",
    label: "Subtle",
    brightness: 1.08,
    saturation: 0.32,
    tint: "#0B1A24",
    oceanColor: "#0B1C27",
    landColor: "#1D323E",
    landDetailMix: 0.28,
    cityLightStrength: 0.65,
    cityLightColor: "#FFE6BE",
    cityThreshold: 0.16,
    rimColor: "#5FD4E8",
    rimIntensity: 0.72,
    rimPower: 3.4,
    atmoOpacity: 0.42,
    warmFlareColor: "#FFD7A3",
    warmFlareIntensity: 0.16,
    shadowDarkness: 0.52,
    meshColor: "#A9D8E4",
    meshOpacity: 0.16,
    meshDotOpacity: 0.42,
    meshDotSize: 1.35,
  },
  medium: {
    id: "medium",
    label: "Medium",
    brightness: 1.04,
    saturation: 0.22,
    tint: "#0B1A24",
    oceanColor: "#0A1822",
    landColor: "#1B303C",
    landDetailMix: 0.16,
    cityLightStrength: 1.35,
    cityLightColor: "#FFE8C2",
    cityThreshold: 0.085,
    rimColor: "#74E1F2",
    rimIntensity: 1.0,
    rimPower: 3.0,
    atmoOpacity: 0.56,
    warmFlareColor: "#FFE0B5",
    warmFlareIntensity: 0.24,
    shadowDarkness: 0.66,
    meshColor: "#C8EAF2",
    meshOpacity: 0.24,
    meshDotOpacity: 0.62,
    meshDotSize: 1.65,
  },
  strong: {
    id: "strong",
    label: "Strongly Stylised",
    brightness: 0.96,
    saturation: 0.05,
    tint: "#091720",
    oceanColor: "#08141D",
    landColor: "#192D3A",
    landDetailMix: 0.05,
    cityLightStrength: 1.05,
    cityLightColor: "#FFF0D6",
    cityThreshold: 0.12,
    rimColor: "#8BEBFF",
    rimIntensity: 1.28,
    rimPower: 2.65,
    atmoOpacity: 0.72,
    warmFlareColor: "#FFE2B8",
    warmFlareIntensity: 0.34,
    shadowDarkness: 0.8,
    meshColor: "#DDF4FA",
    meshOpacity: 0.32,
    meshDotOpacity: 0.78,
    meshDotSize: 1.9,
  },
};

export const DEFAULT_GLOBE_STYLE_ID = "medium";

export function resolveGlobeStyle(overrideId = null) {
  if (overrideId && GLOBE_STYLE_PRESETS[overrideId]) {
    return GLOBE_STYLE_PRESETS[overrideId];
  }
  if (typeof window !== "undefined") {
    const param = new URLSearchParams(window.location.search).get("globeStyle");
    if (param && GLOBE_STYLE_PRESETS[param]) {
      return GLOBE_STYLE_PRESETS[param];
    }
  }
  return GLOBE_STYLE_PRESETS[DEFAULT_GLOBE_STYLE_ID];
}
