import React, { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import Globe from "react-globe.gl";
import * as THREE from "three";

import { fmt, isoTime, riskInt, sev } from "../constants";
import { gmstRadFromIso, temeToGlobe } from "../geoUtils";
import { resolveGlobeStyle } from "../globeStyle";

class GlobeErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    if (this.state.hasError) {
      return this.props.fallback ?? null;
    }
    return this.props.children;
  }
}

const DEFAULT_ALTITUDE = 2.05;
const MIN_ALTITUDE = 1.25;
const MAX_ALTITUDE = 4.2;

function buildStylizedEarthMaterial(style) {
  const loader = new THREE.TextureLoader();
  const nightTex = loader.load("/textures/earth-night.jpg");
  const waterTex = loader.load("/textures/earth-water.png");
  nightTex.colorSpace = THREE.NoColorSpace;
  waterTex.colorSpace = THREE.NoColorSpace;
  nightTex.anisotropy = 4;
  waterTex.anisotropy = 4;

  return new THREE.ShaderMaterial({
    uniforms: {
      uNightMap: { value: nightTex },
      uWaterMap: { value: waterTex },
      uOceanColor: { value: new THREE.Color(style.oceanColor) },
      uLandColor: { value: new THREE.Color(style.landColor) },
      uTint: { value: new THREE.Color(style.tint) },
      uCityColor: { value: new THREE.Color(style.cityLightColor) },
      uRimColor: { value: new THREE.Color(style.rimColor) },
      uWarmColor: { value: new THREE.Color(style.warmFlareColor) },
      uBrightness: { value: style.brightness },
      uSaturation: { value: style.saturation },
      uLandDetailMix: { value: style.landDetailMix },
      uCityStrength: { value: style.cityLightStrength },
      uCityThreshold: { value: style.cityThreshold },
      uRimIntensity: { value: style.rimIntensity },
      uRimPower: { value: style.rimPower },
      uWarmIntensity: { value: style.warmFlareIntensity },
      uShadowDarkness: { value: style.shadowDarkness },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      varying vec3 vNormalView;
      varying vec3 vViewPos;
      varying vec3 vObjPos;
      void main() {
        vUv = uv;
        vObjPos = normalize(position);
        vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
        vViewPos = -mvPos.xyz;
        vNormalView = normalize(normalMatrix * normal);
        gl_Position = projectionMatrix * mvPos;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform sampler2D uNightMap;
      uniform sampler2D uWaterMap;
      uniform vec3 uOceanColor;
      uniform vec3 uLandColor;
      uniform vec3 uTint;
      uniform vec3 uCityColor;
      uniform vec3 uRimColor;
      uniform vec3 uWarmColor;
      uniform float uBrightness;
      uniform float uSaturation;
      uniform float uLandDetailMix;
      uniform float uCityStrength;
      uniform float uCityThreshold;
      uniform float uRimIntensity;
      uniform float uRimPower;
      uniform float uWarmIntensity;
      uniform float uShadowDarkness;

      varying vec2 vUv;
      varying vec3 vNormalView;
      varying vec3 vViewPos;
      varying vec3 vObjPos;

      // Clean 3D hash for zero-stretch spherical city lights (no UV seams or polar smearing!)
      float hash31(vec3 p) {
        p = fract(p * 0.1031);
        p += dot(p, p.zyx + 31.32);
        return fract((p.x + p.y) * p.z);
      }

      vec3 hash33(vec3 p) {
        p = fract(p * vec3(0.1031, 0.1030, 0.0973));
        p += dot(p, p.yxz + 33.33);
        return fract((p.xxy + p.yxx) * p.zyx);
      }

      float noise3(vec3 p) {
        vec3 i = floor(p);
        vec3 f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        float n000 = hash31(i + vec3(0.0, 0.0, 0.0));
        float n100 = hash31(i + vec3(1.0, 0.0, 0.0));
        float n010 = hash31(i + vec3(0.0, 1.0, 0.0));
        float n110 = hash31(i + vec3(1.0, 1.0, 0.0));
        float n001 = hash31(i + vec3(0.0, 0.0, 1.0));
        float n101 = hash31(i + vec3(1.0, 0.0, 1.0));
        float n011 = hash31(i + vec3(0.0, 1.0, 1.0));
        float n111 = hash31(i + vec3(1.0, 1.0, 1.0));
        float nx00 = mix(n000, n100, f.x);
        float nx10 = mix(n010, n110, f.x);
        float nx01 = mix(n001, n101, f.x);
        float nx11 = mix(n011, n111, f.x);
        float nxy0 = mix(nx00, nx10, f.y);
        float nxy1 = mix(nx01, nx11, f.y);
        return mix(nxy0, nxy1, f.z);
      }

      // 3D isotropic pinpoint dots on the unit sphere (guaranteed circular & strictly unstretched)
      float sphereDotLayer(vec3 dir, float scale, float density, float radius) {
        vec3 p = dir * scale;
        vec3 cell = floor(p);
        vec3 f = fract(p);
        float best = 0.0;
        // Check nearest center inside cell with gentle jitter
        float rnd = hash31(cell);
        if (rnd > 1.0 - density) {
          vec3 jitter = 0.22 + 0.56 * hash33(cell + 7.13);
          float d = length(f - jitter);
          float brightness = 0.45 + 0.55 * hash31(cell + 19.7);
          best = smoothstep(radius, 0.0, d) * brightness;
        }
        return best;
      }

      void main() {
        vec3 N = normalize(vNormalView);
        vec3 V = normalize(vViewPos);
        vec3 dir = normalize(vObjPos);

        // Clean water/land mask (0 = solid land, 1 = ocean)
        float waterRaw = texture2D(uWaterMap, vUv).r;
        float land = 1.0 - smoothstep(0.35, 0.65, waterRaw);
        // STRICT interior land mask: guarantees ZERO city lights bleed into coastal oceans
        float strictLand = 1.0 - smoothstep(0.06, 0.20, waterRaw);

        // Keep inhabited continents sparkling while leaving Antarctic ice dark & calm
        float latAbs = abs(dir.y);
        float habMask = 1.0 - smoothstep(0.84, 0.94, latAbs);

        vec3 nightRaw = texture2D(uNightMap, vUv).rgb;
        float luma = dot(nightRaw, vec3(0.299, 0.587, 0.114));

        // Desaturated subtle texture detail for land
        vec3 nightDesat = mix(vec3(luma), nightRaw, uSaturation);
        float detail = clamp(luma * 1.4, 0.0, 0.3);
        vec3 landBase = mix(uLandColor, mix(uLandColor, nightDesat * 1.15 + uTint * 0.4, 0.6), uLandDetailMix);
        landBase += vec3(detail * 0.035 * land);

        // Subtle cyan coastline edge
        float coast = smoothstep(0.30, 0.55, waterRaw) * (1.0 - smoothstep(0.55, 0.85, waterRaw));
        vec3 surface = mix(landBase, uOceanColor, smoothstep(0.35, 0.65, waterRaw));
        surface += uRimColor * coast * 0.095;

        // Soft top-lit hemisphere vs darkened shadow side away from rim light
        vec3 lightDir = normalize(vec3(-0.15, 0.72, 0.68));
        float ndl = dot(N, lightDir) * 0.5 + 0.5;
        float shade = mix(1.0 - uShadowDarkness * 0.65, 1.08, smoothstep(0.18, 0.88, ndl));
        surface *= shade;

        // 1) Real NASA Black Marble warm city lights (masked strictly inside land)
        float warmDiff = max(nightRaw.r - nightRaw.b * 0.72, 0.0);
        float citySignal = warmDiff * 2.25 + max(nightRaw.g - nightRaw.b * 0.82, 0.0) * 1.15 + smoothstep(0.28, 0.9, luma) * 0.45;
        float realMask = smoothstep(uCityThreshold, 0.58, citySignal) * strictLand * habMask;
        float realCore = pow(clamp(realMask, 0.0, 1.0), 1.12);
        float realHalo = smoothstep(uCityThreshold * 0.65, 0.42, citySignal) * strictLand * habMask * 0.22;

        // 2) Isotropic 3D spherical city-light pinpoints (ZERO stretch, STRICTLY inside land masses)
        float regional = noise3(dir * 9.5 + vec3(1.7, 3.2, 5.1));
        float clusterMask = smoothstep(0.22, 0.78, regional);

        float specksFine = sphereDotLayer(dir, 145.0, 0.42 * (0.65 + clusterMask * 0.55), 0.20);
        float specksMed  = sphereDotLayer(dir + vec3(0.37), 82.0, 0.30 * (0.55 + clusterMask * 0.65), 0.19);
        float hubs       = sphereDotLayer(dir + vec3(0.71), 38.0, 0.22 * (0.45 + clusterMask * 0.75), 0.16);

        // Pure crisp spherical pinpoint lights (zero squiggly veins)
        float issLights = (specksFine * 0.62 + specksMed * 0.72 + hubs * 0.92) * strictLand * habMask;

        // Soft pale warm cream/gold glow — zero orange glare, strictly zero bleed into water
        float totalCore = clamp(realCore * 0.75 + issLights * 0.85, 0.0, 1.35) * strictLand;
        float totalHalo = clamp(realHalo + hubs * 0.22, 0.0, 0.75) * strictLand;
        vec3 warmCream = mix(uCityColor, vec3(1.0, 0.97, 0.89), clamp(totalCore * 0.55, 0.0, 0.7));
        surface += warmCream * (totalCore + totalHalo * 0.5) * uCityStrength * mix(0.78, 1.12, ndl);

        // Thin bright cyan Fresnel rim concentrated toward the lit upper limb
        float fresnel = 1.0 - max(dot(N, V), 0.0);
        float rimSharp = pow(clamp(fresnel, 0.0, 1.0), uRimPower);
        float rimLitBias = mix(0.38, 1.18, smoothstep(0.05, 0.85, ndl));
        surface += uRimColor * rimSharp * uRimIntensity * rimLitBias * 0.92;

        // Crisp hairline outer rim highlight
        float hairline = pow(clamp(fresnel, 0.0, 1.0), 9.0);
        surface += mix(uRimColor, vec3(0.86, 0.98, 1.0), 0.45) * hairline * uRimIntensity * 0.55;

        // Faint warm flare on one side (upper-right limb matching reference mood)
        vec3 flareDir = normalize(vec3(0.68, 0.52, 0.52));
        float flareSpot = pow(clamp(dot(N, flareDir), 0.0, 1.0), 2.4);
        surface += uWarmColor * flareSpot * fresnel * uWarmIntensity * 1.45;

        // Final tint & brightness grade
        surface = mix(uTint * 0.4, surface, 0.92) * uBrightness;
        gl_FragColor = vec4(surface, 1.0);
      }
    `,
  });
}

function buildAtmosphereHaloMaterial(style) {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    side: THREE.BackSide,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uRimColor: { value: new THREE.Color(style.rimColor) },
      uWarmColor: { value: new THREE.Color(style.warmFlareColor) },
      uOpacity: { value: style.atmoOpacity },
      uWarmIntensity: { value: style.warmFlareIntensity },
    },
    vertexShader: /* glsl */ `
      varying vec3 vNormalView;
      void main() {
        vNormalView = normalize(normalMatrix * normal);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uRimColor;
      uniform vec3 uWarmColor;
      uniform float uOpacity;
      uniform float uWarmIntensity;
      varying vec3 vNormalView;
      void main() {
        // BackSide normal faces away from camera near edge
        float edge = clamp(0.62 - vNormalView.z, 0.0, 1.0);
        float glow = pow(edge, 3.6);
        vec3 litDir = normalize(vec3(-0.15, 0.72, 0.68));
        float bias = mix(0.28, 1.25, smoothstep(-0.2, 0.85, dot(vNormalView, litDir)));
        vec3 warmDir = normalize(vec3(0.75, 0.45, 0.25));
        float warmMask = pow(clamp(dot(-vNormalView, warmDir), 0.0, 1.0), 3.0);
        vec3 col = mix(uRimColor, uWarmColor, warmMask * uWarmIntensity * 1.4);
        gl_FragColor = vec4(col, glow * uOpacity * bias);
      }
    `,
  });
}

/**
 * Full-viewport stylized 3D Earth globe powered by react-globe.gl + Three.js.
 * Matches the editorial holographic aesthetic of the reference image while
 * preserving exact backend SGP4 tracks, markers, GMST-at-TCA conversion,
 * pulsing conjunction rings, tooltips, and camera interactions.
 */
const GlobeStage = forwardRef(function GlobeStage(
  {
    objectPositions = [],
    positionsTimestampIso = null,
    events = [],
    selected = null,
    onSelectEvent = null,
    track = null,
    showAllNodes = true,
    showOrbits = true,
    autoRotate = false,
    onCameraChange,
    styleId = null,
  },
  ref,
) {
  const containerRef = useRef(null);
  const globeRef = useRef(null);
  const [size, setSize] = useState({ width: window.innerWidth, height: window.innerHeight });

  const style = useMemo(() => resolveGlobeStyle(styleId), [styleId]);
  const earthMaterial = useMemo(() => buildStylizedEarthMaterial(style), [style]);
  const atmoMaterial = useMemo(() => buildAtmosphereHaloMaterial(style), [style]);

  const reducedMotion = useMemo(() => {
    if (typeof window === "undefined" || !window.matchMedia) return false;
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }, []);

  useEffect(() => {
    const updateSize = () => {
      const w = containerRef.current?.clientWidth || window.innerWidth;
      const h = containerRef.current?.clientHeight || window.innerHeight;
      setSize({ width: w, height: h });
    };
    updateSize();
    const ro = new ResizeObserver(updateSize);
    if (containerRef.current) ro.observe(containerRef.current);
    window.addEventListener("resize", updateSize);
    return () => {
      ro.disconnect();
      window.removeEventListener("resize", updateSize);
    };
  }, []);

  // Deterministic twinkling starfield around the globe
  const stars = useMemo(() => {
    const list = [];
    const palette = ["#E8EEF2", "#CFEAF2", "#FFFFFF", "#F4EAD5"];
    let seed = 4219;
    const rand = () => {
      seed = (seed * 16807) % 2147483647;
      return (seed - 1) / 2147483646;
    };
    for (let i = 0; i < 165; i += 1) {
      const sizePx = rand() > 0.88 ? 2.2 : rand() > 0.5 ? 1.45 : 1.0;
      const baseOp = 0.28 + rand() * 0.58;
      list.push({
        id: i,
        left: `${(rand() * 100).toFixed(2)}%`,
        top: `${(rand() * 100).toFixed(2)}%`,
        size: `${sizePx}px`,
        color: palette[Math.floor(rand() * palette.length)],
        opacity: baseOp.toFixed(2),
        duration: `${(2.6 + rand() * 4.4).toFixed(2)}s`,
        delay: `${(rand() * 5).toFixed(2)}s`,
      });
    }
    return list;
  }, []);

  // Idempotently ensure atmosphere halo + geodesic wireframe shield exist in the live Three.js scene
  // (immune to React StrictMode double-mount, Vite HMR, and tab switches)
  const ensureSceneOverlays = () => {
    const globe = globeRef.current;
    if (!globe) return;

    const controls = globe.controls();
    if (controls) {
      controls.enableDamping = true;
      controls.dampingFactor = 0.08;
      controls.minDistance = globe.getGlobeRadius() * (1 + MIN_ALTITUDE * 0.38);
      controls.maxDistance = globe.getGlobeRadius() * 5.2;
      controls.autoRotate = autoRotate && !reducedMotion;
      controls.autoRotateSpeed = 0.45;
    }

    const scene = globe.scene();
    if (!scene) return;
    const radius = globe.getGlobeRadius();
    if (!Number.isFinite(radius) || radius <= 0) return;

    if (!scene.getObjectByName("orbitguard-atmo-halo")) {
      const haloGeo = new THREE.SphereGeometry(radius * 1.17, 64, 64);
      const haloMesh = new THREE.Mesh(haloGeo, atmoMaterial);
      haloMesh.name = "orbitguard-atmo-halo";
      scene.add(haloMesh);
    }

    if (!scene.getObjectByName("orbitguard-geodesic-inner")) {
      const icoGeoInner = new THREE.IcosahedronGeometry(radius * 1.08, 2);
      const wireGeoInner = new THREE.WireframeGeometry(icoGeoInner);
      const wireMatInner = new THREE.LineBasicMaterial({
        color: new THREE.Color(style.meshColor),
        transparent: true,
        opacity: style.meshOpacity,
        depthWrite: false,
      });
      const wireMeshInner = new THREE.LineSegments(wireGeoInner, wireMatInner);
      wireMeshInner.name = "orbitguard-geodesic-inner";
      wireMeshInner.renderOrder = 2;
      scene.add(wireMeshInner);

      const ptsMatInner = new THREE.PointsMaterial({
        color: new THREE.Color(style.meshColor),
        size: style.meshDotSize,
        transparent: true,
        opacity: style.meshDotOpacity,
        depthWrite: false,
      });
      const ptsMeshInner = new THREE.Points(icoGeoInner, ptsMatInner);
      ptsMeshInner.name = "orbitguard-geodesic-dots-inner";
      ptsMeshInner.renderOrder = 3;
      scene.add(ptsMeshInner);
    }

    if (!scene.getObjectByName("orbitguard-geodesic-outer")) {
      const icoGeoOuter = new THREE.IcosahedronGeometry(radius * 1.155, 2);
      const wireGeoOuter = new THREE.WireframeGeometry(icoGeoOuter);
      const wireMatOuter = new THREE.LineBasicMaterial({
        color: new THREE.Color(style.meshColor),
        transparent: true,
        opacity: style.meshOpacity * 0.42,
        depthWrite: false,
      });
      const wireMeshOuter = new THREE.LineSegments(wireGeoOuter, wireMatOuter);
      wireMeshOuter.name = "orbitguard-geodesic-outer";
      wireMeshOuter.renderOrder = 1;
      scene.add(wireMeshOuter);
    }
  };

  const setupScene = () => {
    ensureSceneOverlays();
    const globe = globeRef.current;
    if (globe) {
      globe.pointOfView({ lat: 24, lng: -45, altitude: DEFAULT_ALTITUDE }, 0);
    }
  };

  // Re-check overlays whenever component mounts, updates, or returns from another tab
  useEffect(() => {
    const id = requestAnimationFrame(ensureSceneOverlays);
    return () => cancelAnimationFrame(id);
  });

  // Keep OrbitControls autoRotate synced with CompassControls
  useEffect(() => {
    const globe = globeRef.current;
    if (!globe) return;
    const controls = globe.controls();
    if (controls) {
      controls.autoRotate = autoRotate && !reducedMotion;
      controls.autoRotateSpeed = 0.45;
    }
  }, [autoRotate, reducedMotion]);

  // Expose camera controls to parent
  useImperativeHandle(ref, () => ({
    zoomIn() {
      const g = globeRef.current;
      if (!g) return;
      const pov = g.pointOfView();
      const nextAlt = Math.max(MIN_ALTITUDE, pov.altitude - 0.32);
      g.pointOfView({ lat: pov.lat, lng: pov.lng, altitude: nextAlt }, reducedMotion ? 0 : 350);
      onCameraChange?.({ zoom: +(DEFAULT_ALTITUDE / nextAlt).toFixed(1), lng: pov.lng });
    },
    zoomOut() {
      const g = globeRef.current;
      if (!g) return;
      const pov = g.pointOfView();
      const nextAlt = Math.min(MAX_ALTITUDE, pov.altitude + 0.38);
      g.pointOfView({ lat: pov.lat, lng: pov.lng, altitude: nextAlt }, reducedMotion ? 0 : 350);
      onCameraChange?.({ zoom: +(DEFAULT_ALTITUDE / nextAlt).toFixed(1), lng: pov.lng });
    },
    resetView() {
      const g = globeRef.current;
      if (!g) return;
      const target = conjunctionPoint ?? { lat: 24, lng: -45 };
      g.pointOfView(
        { lat: target.lat, lng: target.lng, altitude: DEFAULT_ALTITUDE },
        reducedMotion ? 0 : 650,
      );
      onCameraChange?.({ zoom: 1.0, lng: target.lng });
    },
    flyTo(lat, lng, altitude = DEFAULT_ALTITUDE) {
      const g = globeRef.current;
      if (!g || !Number.isFinite(lat) || !Number.isFinite(lng)) return;
      g.pointOfView({ lat, lng, altitude }, reducedMotion ? 0 : 950);
    },
  }));

  // Single GMST for the selected event (exact TCA GMST from backend track)
  const activeGmst = useMemo(() => {
    if (track?.gmst_rad_at_tca != null) return track.gmst_rad_at_tca;
    if (selected?.closest_approach_iso) return gmstRadFromIso(selected.closest_approach_iso);
    if (positionsTimestampIso) return gmstRadFromIso(positionsTimestampIso);
    return 0;
  }, [track, selected, positionsTimestampIso]);

  // Conjunction midpoint on globe (converted using SAME GMST at TCA)
  const conjunctionPoint = useMemo(() => {
    if (!selected) return null;
    const posA = Array.isArray(selected.position_a_km) ? selected.position_a_km : null;
    const posB = Array.isArray(selected.position_b_km) ? selected.position_b_km : null;
    if (!posA) return null;
    const mid = posB
      ? [(posA[0] + posB[0]) / 2, (posA[1] + posB[1]) / 2, (posA[2] + posB[2]) / 2]
      : posA;
    return temeToGlobe(mid, activeGmst);
  }, [selected, activeGmst]);

  // Fly camera to conjunction when a row is selected
  useEffect(() => {
    if (!conjunctionPoint || !globeRef.current) return;
    const targetLat = Math.max(-68, Math.min(68, conjunctionPoint.lat - 12));
    globeRef.current.pointOfView(
      { lat: targetLat, lng: conjunctionPoint.lng, altitude: DEFAULT_ALTITUDE },
      reducedMotion ? 0 : 900,
    );
  }, [selected?.norad_id_a, selected?.norad_id_b, track?.tca_iso]); // eslint-disable-line react-hooks/exhaustive-deps

  // All tracked object nodes — crisp floating 3D spheres at exact TCA altitude
  const nodeData = useMemo(() => {
    const source =
      track?.tracked_positions_at_tca?.length
        ? track.tracked_positions_at_tca
        : objectPositions;
    if (!Array.isArray(source) || !source.length) return [];

    const idA = selected ? String(selected.norad_id_a) : null;
    const idB = selected ? String(selected.norad_id_b) : null;

    return source
      .map((obj) => {
        const g = temeToGlobe(obj.position_km, activeGmst);
        if (!g) return null;
        const isPrimary = idA && String(obj.norad_id) === idA;
        const isSecondary = idB && String(obj.norad_id) === idB;
        if (!showAllNodes && !isPrimary && !isSecondary) return null;
        return {
          ...g,
          norad_id: obj.norad_id,
          name: obj.name,
          isPrimary,
          isSecondary,
          color: isPrimary ? "#F2F7FA" : isSecondary ? "#5FD4E8" : "#C9DFE8",
          opacity: isPrimary ? 1.0 : isSecondary ? 0.96 : 0.62,
          size: isPrimary ? 1.45 : isSecondary ? 1.3 : 0.62,
          altitude: g.altFrac,
        };
      })
      .filter(Boolean);
  }, [track, objectPositions, selected, activeGmst, showAllNodes]);

  const sharedSphereGeo = useMemo(() => new THREE.SphereGeometry(1, 10, 10), []);

  const createNodeObject = (d) => {
    const mat = new THREE.MeshBasicMaterial({
      color: new THREE.Color(d.color),
      transparent: true,
      opacity: d.opacity,
    });
    const mesh = new THREE.Mesh(sharedSphereGeo, mat);
    mesh.scale.setScalar(d.size);
    return mesh;
  };

  const updateNodePosition = (obj, d) => {
    if (!globeRef.current) return;
    const coords = globeRef.current.getCoords(d.lat, d.lng, d.altitude);
    obj.position.set(coords.x, coords.y, coords.z);
    obj.scale.setScalar(d.size);
  };

function riskTier(score) {
  const s = Number(score) || 0;
  if (s >= 70) return { key: "tier-high", color: "#E5484D", rgb: "229, 72, 77", label: "High risk" };
  if (s >= 40) return { key: "tier-med", color: "#E5A13A", rgb: "229, 161, 58", label: "Elevated risk" };
  return { key: "tier-low", color: "#5FD4E8", rgb: "95, 212, 232", label: "Low risk" };
}

  // Selected pair bright arcs (1 orbital period, 30s steps) + near-TCA segment colored by Risk score
  const pathsData = useMemo(() => {
    if (!showOrbits || !track) return [];

    const toPts = (positions, offsets) => {
      const all = [];
      const near = [];
      for (let i = 0; i < positions.length; i += 1) {
        const g = temeToGlobe(positions[i], activeGmst);
        if (!g) continue;
        const pt = [g.lat, g.lng, g.altFrac];
        all.push(pt);
        if (Math.abs(offsets[i] ?? 9999) <= 210) {
          near.push(pt);
        }
      }
      return { all, near };
    };

    const a = toPts(track.arc_positions_a_km ?? [], track.arc_t_offsets_from_tca_s_a ?? []);
    const b = toPts(track.arc_positions_b_km ?? [], track.arc_t_offsets_from_tca_s_b ?? []);

    const out = [];
    if (a.all.length > 1) {
      out.push({
        id: "arc-a",
        points: a.all,
        color: "rgba(240, 245, 248, 0.9)",
        stroke: 1.3,
        dashLen: 1,
        dashGap: 0,
      });
    }
    if (b.all.length > 1) {
      out.push({
        id: "arc-b",
        points: b.all,
        color: "rgba(95, 212, 232, 0.85)",
        stroke: 1.25,
        dashLen: 0.012,
        dashGap: 0.008,
      });
    }
    // Match near-TCA highlight strictly to the selected event's Risk score tier
    const tier = riskTier(selected?.risk_score);
    const tcaColor = tier.color;

    if (a.near.length > 1) {
      out.push({
        id: "arc-a-tca",
        points: a.near,
        color: tcaColor,
        stroke: 2.3,
        dashLen: 1,
        dashGap: 0,
      });
    }
    if (b.near.length > 1) {
      out.push({
        id: "arc-b-tca",
        points: b.near,
        color: tcaColor,
        stroke: 2.2,
        dashLen: 1,
        dashGap: 0,
      });
    }
    return out;
  }, [showOrbits, track, activeGmst, selected?.risk_score]);

  // Pulsing rings for ALL conjunction events colored by Risk score (>=70 Red, 40-69 Amber, <40 Cyan)
  const ringsData = useMemo(() => {
    const list = Array.isArray(events) && events.length ? events : selected ? [selected] : [];
    const selKey = selected ? `${selected.norad_id_a}-${selected.norad_id_b}` : null;

    return list
      .map((ev) => {
        const posA = Array.isArray(ev.position_a_km) ? ev.position_a_km : null;
        const posB = Array.isArray(ev.position_b_km) ? ev.position_b_km : null;
        if (!posA) return null;
        const isSel = selKey && `${ev.norad_id_a}-${ev.norad_id_b}` === selKey;
        const gVal = isSel && track?.gmst_rad_at_tca != null
          ? track.gmst_rad_at_tca
          : gmstRadFromIso(ev.closest_approach_iso);
        const mid = posB
          ? [(posA[0] + posB[0]) / 2, (posA[1] + posB[1]) / 2, (posA[2] + posB[2]) / 2]
          : posA;
        const pt = temeToGlobe(mid, gVal);
        if (!pt) return null;
        const tier = riskTier(ev.risk_score);
        const isHigh = tier.key === "tier-high";
        return {
          lat: pt.lat,
          lng: pt.lng,
          altitude: pt.altFrac + 0.008,
          rgb: tier.rgb,
          maxR: isHigh ? (isSel ? 7.2 : 5.2) : isSel ? 5.6 : 3.2,
          speed: reducedMotion ? 0 : isHigh ? 1.85 : isSel ? 1.45 : 0.9,
          period: reducedMotion ? 0 : isHigh ? 1050 : isSel ? 1250 : 1850,
        };
      })
      .filter(Boolean);
  }, [events, selected, track, reducedMotion]);

  // HTML conjunction markers for ALL events (clickable; selected shows full frosted tooltip)
  const htmlData = useMemo(() => {
    const list = Array.isArray(events) && events.length ? events : selected ? [selected] : [];
    const selKey = selected ? `${selected.norad_id_a}-${selected.norad_id_b}` : null;

    return list
      .map((ev) => {
        const posA = Array.isArray(ev.position_a_km) ? ev.position_a_km : null;
        const posB = Array.isArray(ev.position_b_km) ? ev.position_b_km : null;
        if (!posA) return null;
        const isSel = selKey && `${ev.norad_id_a}-${ev.norad_id_b}` === selKey;
        const gVal = isSel && track?.gmst_rad_at_tca != null
          ? track.gmst_rad_at_tca
          : gmstRadFromIso(ev.closest_approach_iso);
        const mid = posB
          ? [(posA[0] + posB[0]) / 2, (posA[1] + posB[1]) / 2, (posA[2] + posB[2]) / 2]
          : posA;
        const pt = temeToGlobe(mid, gVal);
        if (!pt) return null;
        return {
          lat: pt.lat,
          lng: pt.lng,
          altitude: pt.altFrac + (isSel ? 0.015 : 0.011),
          event: ev,
          isSelected: Boolean(isSel),
        };
      })
      .filter(Boolean);
  }, [events, selected, track]);

  const htmlElementBuilder = (d) => {
    const ev = d.event;
    const tier = riskTier(ev.risk_score);
    const tierClass =
      tier.key === "tier-high"
        ? "tier-critical"
        : tier.key === "tier-med"
          ? "tier-risky"
          : "tier-low";
    const wrap = document.createElement("div");
    wrap.className = `globe-ca-marker is-${sev(ev.urgency)} ${tierClass} ${d.isSelected ? "is-selected" : ""}`;
    wrap.title = `${ev.object_a} × ${ev.object_b} — Risk ${riskInt(ev.risk_score)}/100 · TCA urgency: ${ev.urgency} · Miss ${fmt(ev.miss_distance_km, 2)} km`;
    wrap.innerHTML = `
      <span class="globe-ca-dot"></span>
      <div class="globe-ca-tooltip">
        <div class="globe-ca-head">
          <span>${ev.object_a} × ${ev.object_b}</span>
        </div>
        <div class="globe-ca-stats">
          <span>Risk score <strong class="ca-urg ca-urg-${tierClass}">${riskInt(ev.risk_score)}/100</strong> · Urgency: ${ev.urgency}</span>
          <span>Miss <b>${fmt(ev.miss_distance_km, 2)} km</b></span>
          <span>TCA <b>${isoTime(ev.closest_approach_iso)}Z</b> (T+${fmt(ev.time_to_closest_approach_hours, 1)} h)</span>
        </div>
      </div>
    `;
    wrap.addEventListener("click", (e) => {
      e.stopPropagation();
      if (onSelectEvent) onSelectEvent(ev);
    });
    return wrap;
  };

  return (
    <div ref={containerRef} className="globe-stage">
      {/* Twinkling starfield in the empty space around the globe */}
      <div className="stage-stars" aria-hidden="true">
        {stars.map((s) => (
          <span
            key={s.id}
            className={`twinkle-star ${reducedMotion ? "is-static" : ""}`}
            style={{
              left: s.left,
              top: s.top,
              width: s.size,
              height: s.size,
              backgroundColor: s.color,
              opacity: s.opacity,
              animationDuration: s.duration,
              animationDelay: s.delay,
              boxShadow: s.size === "2.2px" ? `0 0 6px ${s.color}` : "none",
            }}
          />
        ))}
      </div>

      {/* Soft ambient cyan glow directly behind globe */}
      <div className="globe-backglow" aria-hidden="true" />

      {/* 3D react-globe.gl canvas with custom stylized ShaderMaterial */}
      <div className="globe-canvas-layer">
        <GlobeErrorBoundary
          fallback={<div className="globe-webgl-fallback">3D WebGL view unavailable in this browser. Use the Projections tab for 2D Radar View.</div>}
        >
          <Globe
            ref={globeRef}
            width={size.width}
            height={size.height}
            backgroundColor="rgba(0,0,0,0)"
            globeMaterial={earthMaterial}
            showAtmosphere={false}
            animateIn={false}
            onGlobeReady={setupScene}
            onZoom={(pov) => {
              if (!pov) return;
              onCameraChange?.({
                zoom: +(DEFAULT_ALTITUDE / Math.max(MIN_ALTITUDE, pov.altitude)).toFixed(1),
                lng: pov.lng,
              });
            }}
            customLayerData={nodeData}
            customThreeObject={createNodeObject}
            customThreeObjectUpdate={updateNodePosition}
            customLayerLabel={(d) => `${d.name} (NORAD ${d.norad_id}) · Alt ${fmt(d.altKm, 0)} km`}
            pathsData={pathsData}
            pathPoints="points"
            pathPointLat={(p) => p[0]}
            pathPointLng={(p) => p[1]}
            pathPointAlt={(p) => p[2]}
            pathColor="color"
            pathStroke="stroke"
            pathDashLength="dashLen"
            pathDashGap="dashGap"
            pathDashAnimateTime={0}
            pathTransitionDuration={0}
            ringsData={ringsData}
            ringLat="lat"
            ringLng="lng"
            ringAltitude="altitude"
            ringColor={(d) => (t) => `rgba(${d.rgb}, ${Math.max(0, 1 - t)})`}
            ringMaxRadius="maxR"
            ringPropagationSpeed="speed"
            ringRepeatPeriod="period"
            htmlElementsData={htmlData}
            htmlLat="lat"
            htmlLng="lng"
            htmlAltitude="altitude"
            htmlElement={htmlElementBuilder}
          />
        </GlobeErrorBoundary>
      </div>

      {/* Soft cinematic vignette */}
      <div className="stage-vignette" aria-hidden="true" />

      {/* Tiny risk-score color legend */}
      <div className="globe-risk-legend" aria-label="Globe marker color legend">
        <span>Globe color (Risk score):</span>
        <span className="leg-item"><i className="leg-red" />≥70</span>
        <span className="leg-item"><i className="leg-amber" />40–69</span>
        <span className="leg-item"><i className="leg-cyan" />&lt;40</span>
      </div>
    </div>
  );
});

export default GlobeStage;
