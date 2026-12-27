/**
 * Pure TEME (km) -> Earth-fixed geodetic (lat, lng, altitude) conversion
 * using a SINGLE GMST angle (matching backend/app/frames.py gmst_rad).
 *
 * react-globe.gl expects altitude as a fraction of Earth radius (R_E = 6378.137 km).
 */

const EARTH_RADIUS_KM = 6378.137;
const RAD_TO_DEG = 180 / Math.PI;

/**
 * Compute IAU 1982 GMST (radians) at UTC ISO string (zero UT1-UTC offset).
 * Matches backend/app/frames.py:gmst_rad().
 */
export function gmstRadFromIso(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 0;
  const j2000Ms = Date.UTC(2000, 0, 1, 12, 0, 0);
  const dtDays = (d.getTime() - j2000Ms) / 86_400_000;
  const tUt1 = dtDays / 36525.0;
  const gmstSec =
    67310.54841 +
    (876600.0 * 3600.0 + 8640184.812866) * tUt1 +
    0.093104 * tUt1 * tUt1 -
    6.2e-6 * tUt1 * tUt1 * tUt1;
  return (((gmstSec % 86400.0) + 86400.0) % 86400.0) / 86400.0 * (2.0 * Math.PI);
}

/**
 * Rotate a TEME position vector [x, y, z] (km) by a fixed GMST (radians)
 * into Earth-fixed [ex, ey, ez] (km), then convert to spherical geocentric
 * { lat, lng, altKm, altFrac }.
 */
export function temeToGlobe(posKm, gmstRad) {
  if (!Array.isArray(posKm) || posKm.length < 3) return null;
  const [x, y, z] = posKm;
  if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) return null;

  const c = Math.cos(gmstRad);
  const s = Math.sin(gmstRad);
  // Rz(+gmst) converts inertial TEME -> Earth-fixed PEF
  const ex = c * x + s * y;
  const ey = -s * x + c * y;
  const ez = z;

  const r = Math.hypot(ex, ey, ez);
  if (r <= 0) return null;

  const lat = Math.asin(Math.max(-1, Math.min(1, ez / r))) * RAD_TO_DEG;
  const lng = Math.atan2(ey, ex) * RAD_TO_DEG;
  const altKm = r - EARTH_RADIUS_KM;
  return {
    lat,
    lng,
    altKm,
    // Keep altitude fraction visually legible on the globe (true scale for LEO ~0.06-0.25)
    altFrac: Math.max(0.01, altKm / EARTH_RADIUS_KM),
  };
}
