/**
 * 카카오맵 SDK 가운데 이 앱이 쓰는 부분만 Leaflet과 OpenStreetMap으로 흉내 낸다.
 * 지도 화면(NearbyMap·RouteMap)은 이것이 카카오맵인지 알지 못한다.
 */
import L from "leaflet";
import "leaflet/dist/leaflet.css";

import { searchDemoPlaces } from "./demoPlaces.ts";
import "./map.css";

/** 카카오 레벨 3이 1px에 약 1m로, 확대 단계 17과 비슷하다 */
const LEVEL_PLUS_ZOOM = 20;
const MAX_ZOOM = 19;
const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const CREDIT =
  '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';
const EVENTS = {
  dragend: "dragend",
  zoom_changed: "zoomend",
  click: "click",
  idle: "moveend",
} as const;
type MapEvent = keyof typeof EVENTS;

class LatLng {
  readonly at: L.LatLng;
  constructor(lat: number, lng: number) {
    this.at = L.latLng(lat, lng);
  }
  getLat() {
    return this.at.lat;
  }
  getLng() {
    return this.at.lng;
  }
}

class LatLngBounds {
  readonly box = L.latLngBounds([]);
  extend(p: LatLng) {
    this.box.extend(p.at);
  }
}

class OpenMap {
  readonly map: L.Map;
  constructor(el: HTMLElement, o: { center: LatLng; level: number }) {
    this.map = L.map(el, {
      center: o.center.at,
      zoom: LEVEL_PLUS_ZOOM - o.level,
      maxZoom: MAX_ZOOM,
      zoomControl: false,
      attributionControl: false,
    });
    L.control
      .attribution({ position: "topleft", prefix: false })
      .addAttribution(CREDIT)
      .addTo(this.map);
    L.tileLayer(TILES, { maxZoom: MAX_ZOOM }).addTo(this.map);
  }
  getCenter() {
    const c = this.map.getCenter();
    return new LatLng(c.lat, c.lng);
  }
  getLevel() {
    return LEVEL_PLUS_ZOOM - this.map.getZoom();
  }
  getProjection() {
    return {
      containerPointFromCoords: (p: LatLng) => this.map.latLngToContainerPoint(p.at),
    };
  }
  relayout() {
    this.map.invalidateSize({ animate: false });
  }
  setCenter(p: LatLng) {
    this.map.setView(p.at, undefined, { animate: false });
  }
  panTo(p: LatLng) {
    this.map.panTo(p.at);
  }
  setBounds(b: LatLngBounds, top: number, right: number, bottom: number, left: number) {
    this.map.fitBounds(b.box, {
      paddingTopLeft: [left, top],
      paddingBottomRight: [right, bottom],
      maxZoom: MAX_ZOOM - 1,
      animate: false,
    });
  }
}

/** Leaflet은 화면 세로 위치를 z-index에 더한다. 그보다 크게 벌려 zIndex 순서를 지킨다 */
const Z_STEP = 10_000;

/** 지도에 붙였다 떼는 것들의 공통 부분 */
class Overlay {
  constructor(protected readonly layer: L.Layer) {}
  setMap(m: OpenMap | null) {
    if (m) this.layer.addTo(m.map);
    else this.layer.remove();
  }
}

function pointMarker(at: L.LatLng, html: HTMLElement, z: number) {
  return L.marker(at, {
    icon: L.divIcon({ html, className: "w-map-point", iconSize: [0, 0] }),
    interactive: false,
    keyboard: false,
    zIndexOffset: z * Z_STEP,
  });
}

class CustomOverlay extends Overlay {
  private readonly marker: L.Marker;
  constructor(o: {
    position: LatLng;
    content: HTMLElement;
    xAnchor: number;
    yAnchor: number;
    zIndex: number;
    clickable?: boolean;
  }) {
    const box = document.createElement("div");
    box.style.cssText = `position:absolute;transform:translate(${-o.xAnchor * 100}%,${-o.yAnchor * 100}%)`;
    box.appendChild(o.content);
    if (o.clickable) {
      box.style.pointerEvents = "auto";
      L.DomEvent.disableClickPropagation(box);
    }
    const marker = pointMarker(o.position.at, box, o.zIndex);
    super(marker);
    this.marker = marker;
  }
  setZIndex(z: number) {
    this.marker.setZIndexOffset(z * Z_STEP);
  }
}

/** 선 끝에 놓는, 가는 방향을 가리키는 화살표 */
function arrow(path: L.LatLng[], color: string) {
  const [a, b] = path.slice(-2).map((p) => L.CRS.EPSG3857.project(p));
  const el = document.createElement("div");
  el.className = "w-map-arrow";
  el.style.background = color;
  el.style.transform = `translate(-50%,-50%) rotate(${Math.atan2(b.x - a.x, b.y - a.y)}rad)`;
  return pointMarker(path[path.length - 1], el, 0);
}

class Polyline extends Overlay {
  constructor(o: {
    path: LatLng[];
    strokeWeight: number;
    strokeColor: string;
    strokeOpacity: number;
    strokeStyle: string;
    endArrow?: boolean;
  }) {
    const path = o.path.map((p) => p.at);
    const line = L.polyline(path, {
      weight: o.strokeWeight,
      color: o.strokeColor,
      opacity: o.strokeOpacity,
      dashArray: o.strokeStyle === "shortdash" ? "6 6" : undefined,
      lineCap: o.strokeStyle === "shortdash" ? "butt" : "round",
      interactive: false,
    });
    super(o.endArrow ? L.layerGroup([line, arrow(path, o.strokeColor)]) : line);
  }
}

const Status = { OK: "OK", ZERO_RESULT: "ZERO_RESULT" };
type SearchCallback = (result: unknown[], status: string) => void;

export const openMaps = {
  Map: OpenMap,
  LatLng,
  LatLngBounds,
  CustomOverlay,
  Polyline,
  event: {
    addListener: (m: OpenMap, type: MapEvent, fn: () => void) => m.map.on(EVENTS[type], fn),
    removeListener: (m: OpenMap, type: MapEvent, fn: () => void) => m.map.off(EVENTS[type], fn),
  },
  services: {
    Status,
    Geocoder: class {
      addressSearch(_query: string, cb: SearchCallback) {
        cb([], Status.ZERO_RESULT);
      }
    },
    Places: class {
      keywordSearch(query: string, cb: SearchCallback) {
        const found = searchDemoPlaces(query);
        cb(found, found.length ? Status.OK : Status.ZERO_RESULT);
      }
    },
  },
};
