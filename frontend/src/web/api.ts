/**
 * 웹 전시용 API: 서버를 부르지 않고 저장해 둔 데이터로 답한다.
 * 즐겨찾기와 설정은 이 브라우저에만 저장한다.
 */
import { ApiError, api as live } from "../api/client.ts";
import type {
  ComplexCandidate,
  Connector,
  Favorite,
  FavoriteKind,
  FavoritesResponse,
  FavoriteStatus,
  HighwayNode,
  NearbyRestArea,
  NearbyStation,
  Speed,
  UserRoute,
} from "../api/types";
import {
  highways,
  loadRestArea,
  loadStations,
  nodes,
  takenAt,
  type DemoStation,
} from "./demoData.ts";

export { ApiError };

// ── 이 브라우저의 저장소 ────────────────────────────
interface Saved {
  connector: Connector;
  favorites: { id: number; kind: FavoriteKind; ref: string }[];
  routes: { id: number; favorite: boolean; recent: boolean; visits: number; at: string }[];
}
const KEY = "chargeflow:demo";
const MAX_FAVORITES = 10;
const MAX_RECENT = 10;
let memory: Saved = { connector: "", favorites: [], routes: [] };

function load(): Saved {
  try {
    memory = { ...memory, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    // 저장소를 못 쓰면 이번 방문 동안만 유지한다
  }
  return memory;
}
function save(patch: Partial<Saved>) {
  memory = { ...load(), ...patch };
  try {
    localStorage.setItem(KEY, JSON.stringify(memory));
  } catch {
    // 위와 같다
  }
}

// ── 주변 충전소 (chargeflow/services/nearby.py의 검색과 같은 순서) ──
const RADII_KM = [5, 10, 20, 30];
const MIN_AVAILABLE = 3;
const MAX_AVAILABLE = 20;
const MAX_OTHER = 10;
const MAX_RESTRICTED = 20;

function distanceKm(aLat: number, aLng: number, bLat: number, bLng: number) {
  const r = Math.PI / 180;
  const h =
    Math.sin(((bLat - aLat) * r) / 2) ** 2 +
    Math.cos(aLat * r) * Math.cos(bLat * r) * Math.sin(((bLng - aLng) * r) / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}

const suits = (s: DemoStation, connector: Connector, minKw: number) =>
  (!connector || (s.connectors as string[]).includes(connector)) && s.power_kw >= minKw;

async function nearbyStations(
  lat: number,
  lng: number,
  connector: Connector,
  minKw = 0,
  speed: Speed = "all",
  restricted = false,
) {
  const all: NearbyStation[] = (await loadStations(speed))
    .map((s) => ({
      ...s,
      distance_km: +distanceKm(lat, lng, +s.latitude, +s.longitude).toFixed(1),
    }))
    .sort((a, b) => a.distance_km - b.distance_km);
  if (!all.length || all[0].distance_km > RADII_KM[1]) {
    throw new ApiError(
      400,
      "전시용 화면에는 주요 도시와 관광지만 담겨 있어요. 다른 지역을 골라 주세요.",
    );
  }
  const open = all.filter(
    (s) => suits(s, connector, minKw) && (restricted || !s.restricted),
  );
  const isFree = (s: NearbyStation) => !s.restricted && s.state === "available";
  const radius =
    RADII_KM.find(
      (km) => open.filter((s) => s.distance_km <= km && isFree(s)).length >= MIN_AVAILABLE,
    ) ?? RADII_KM[RADII_KM.length - 1];
  const found = open.filter((s) => s.distance_km <= radius);
  const stations = [
    ...found.filter(isFree).slice(0, MAX_AVAILABLE),
    ...found.filter((s) => !s.restricted && !isFree(s)).slice(0, MAX_OTHER),
    ...found.filter((s) => s.restricted).slice(0, MAX_RESTRICTED),
  ].sort((a, b) => a.distance_km - b.distance_km);
  return { radius_km: radius, fetched_at: takenAt, stations, feed_stale: false };
}

// ── 아파트와 내 충전소 ───────────────────────────────
/** 저장한 데이터에는 공동주택 표시가 없어 이름으로 고른다 */
const APARTMENT =
  /아파트|단지|자이|푸르지오|래미안|힐스테이트|아이파크|더샵|e편한|롯데캐슬|주공|센트레빌|스위첸|마을|타운|빌리지/;

async function complexes(): Promise<(ComplexCandidate & { stations: DemoStation[] })[]> {
  const byAddress = new Map<string, DemoStation[]>();
  for (const s of await loadStations("all")) {
    if (!s.restricted || !s.address || !APARTMENT.test(s.name)) continue;
    byAddress.set(s.address, [...(byAddress.get(s.address) ?? []), s]);
  }
  return [...byAddress].map(([address, stations]) => {
    const chargers = stations.reduce((n, s) => n + s.total, 0);
    return {
      address,
      stations,
      name: stations.map((s) => s.name).sort((a, b) => a.length - b.length)[0],
      latitude: stations[0].latitude,
      longitude: stations[0].longitude,
      stat_ids: stations.map((s) => s.stat_id),
      station_count: stations.length,
      charger_count: chargers,
      slow_count: stations.reduce((n, s) => n + (s.speed === "slow" ? s.total : 0), 0),
    };
  });
}

function countUp(stations: DemoStation[], minKw: number): FavoriteStatus {
  const { connector } = load();
  const sum = { available: 0, charging: 0, offline: 0, unknown: 0, total: 0, matched: 0 };
  for (const s of stations.filter((x) => suits(x, connector, minKw))) {
    sum.matched += s.total;
    if (s.state === "unknown") {
      sum.unknown += s.total;
      continue;
    }
    sum.available += s.available;
    sum.charging += s.charging;
    sum.offline += s.offline;
    sum.total += s.total;
  }
  return sum;
}

/** 속도별 목록마다 담긴 충전소가 달라서 셋을 모두 찾는다 */
async function findStation(statId: string) {
  for (const speed of ["all", "fast", "slow"] as const) {
    const s = (await loadStations(speed)).find((x) => x.stat_id === statId);
    if (s) return s;
  }
}

async function myStations(minKw = 0): Promise<FavoritesResponse> {
  const { favorites } = load();
  if (!favorites.length) return { favorites: [], pending_feedback: null, max: MAX_FAVORITES };
  const homes = await complexes();
  const stations = await Promise.all(
    favorites.map((f) => (f.kind === "station" ? findStation(f.ref) : undefined)),
  );
  const rows = favorites.flatMap((f, i): Favorite[] => {
    const home = f.kind === "complex" ? homes.find((c) => c.address === f.ref) : undefined;
    const station = stations[i];
    const at = home ?? station;
    if (!at) return [];
    return [
      {
        ...f,
        name: at.name,
        address: at.address,
        latitude: at.latitude,
        longitude: at.longitude,
        status: countUp(home?.stations ?? [station!], minKw),
        notify: { active: false, deliverable: false },
      },
    ];
  });
  return { favorites: rows, pending_feedback: null, max: MAX_FAVORITES };
}

async function addMyStation(kind: FavoriteKind, ref: string) {
  const { favorites } = load();
  if (!favorites.some((f) => f.kind === kind && f.ref === ref)) {
    if (favorites.length >= MAX_FAVORITES)
      throw new ApiError(400, `내 충전소는 ${MAX_FAVORITES}곳까지 둘 수 있어요.`);
    const known =
      kind === "station"
        ? (await findStation(ref)) != null
        : (await complexes()).some((c) => c.address === ref);
    if (!known) throw new ApiError(404, "전시용 화면에서는 이 충전소를 담을 수 없어요.");
    save({
      favorites: [...favorites, { id: Math.max(0, ...favorites.map((f) => f.id)) + 1, kind, ref }],
    });
  }
  return myStations();
}

// ── 고속도로 ─────────────────────────────────────
interface RestArea extends NearbyRestArea {
  congestion: NonNullable<HighwayNode["congestion"]>;
}
const restAreas: RestArea[] = Object.entries(nodes).flatMap(([key, list]) =>
  list.nodes.flatMap((n) =>
    n.node_type === "RA" && n.congestion
      ? [
          {
            id: n.id,
            name: n.name,
            highway_code: key.split("/")[0],
            highway_name: list.highway,
            direction: list.direction,
            latitude: n.latitude,
            longitude: n.longitude,
            distance_km: 0,
            congestion: n.congestion,
          },
        ]
      : [],
  ),
);

function nodeList(code: string, direction: string) {
  const list = nodes[`${code}/${direction}`];
  if (!list) throw new ApiError(404, "없는 노선이에요.");
  return list;
}

async function restArea(id: number) {
  const data = await loadRestArea(id);
  if (!data) throw new ApiError(404, "없는 휴게소예요.");
  return data;
}

function userRoute(id: number): UserRoute {
  const ra = restAreas.find((r) => r.id === id);
  if (!ra) throw new ApiError(404, "없는 휴게소예요.");
  const saved = load().routes.find((r) => r.id === id);
  return {
    ra_node_id: id,
    name: ra.name,
    highway_code: ra.highway_code,
    highway_name: ra.highway_name,
    direction: ra.direction,
    is_favorite: saved?.favorite ?? false,
    notify_enabled: false,
    visit_count: saved?.visits ?? 0,
    last_used_at: saved?.at ?? takenAt,
    congestion: ra.congestion,
  };
}

/** 휴게소 기록을 바꾸고 맨 앞으로 옮긴다 */
function touchRoute(id: number, patch: Partial<Saved["routes"][number]>) {
  const { routes } = load();
  const old = routes.find((r) => r.id === id) ?? {
    id,
    favorite: false,
    recent: false,
    visits: 0,
    at: takenAt,
  };
  save({ routes: [{ ...old, ...patch }, ...routes.filter((r) => r.id !== id)] });
  return userRoute(id);
}

const KM_PER_HOUR = 90;
const noAlerts = () => Promise.reject(new ApiError(400, "알림은 토스 앱에서만 받을 수 있어요."));

export const api: typeof live = {
  highways: async () => highways,
  nodes: async (code, direction, type = "RA") => {
    const list = nodeList(code, direction);
    return type === "ALL"
      ? list
      : { ...list, nodes: list.nodes.filter((n) => n.node_type === "RA") };
  },
  trip: async (code, direction, from, to) => {
    const list = nodeList(code, direction);
    const a = list.nodes.find((n) => n.id === from);
    const b = list.nodes.find((n) => n.id === to);
    if (!a || !b) throw new ApiError(404, "구간을 찾지 못했어요.");
    const [start, end] = [a.distance_from_start_km, b.distance_from_start_km];
    return {
      highway: list.highway,
      direction,
      from: { id: a.id, name: a.name },
      to: { id: b.id, name: b.name },
      total_km: end - start,
      stops: list.nodes.flatMap((n) => {
        const km = n.distance_from_start_km - start;
        if (!n.congestion || n.node_type !== "RA" || km < 0 || km > end - start) return [];
        return [
          {
            id: n.id,
            name: n.name,
            km_from_start: km,
            eta_minutes: Math.round((km / KM_PER_HOUR) * 60),
            congestion: n.congestion,
            forecast: null,
          },
        ];
      }),
    };
  },
  // 진행 방향은 따지지 않는다. 앱은 direction_matched가 false면 방향을 묻는다
  nearest: async (lat, lng, _heading, limit = 5) => ({
    direction_matched: false,
    stations: restAreas
      .map((r) => ({
        ...r,
        distance_km: +distanceKm(lat, lng, +r.latitude, +r.longitude).toFixed(2),
      }))
      .sort((a, b) => a.distance_km - b.distance_km)
      .slice(0, limit),
  }),
  nearbyStations,
  pattern: async (id) => (await restArea(id)).pattern,
  bypass: async (id, maxMinutes = 15) => {
    const d = await restArea(id);
    return maxMinutes > 15 ? (d.wide ?? d.near) : d.near;
  },

  searchComplexes: async (q) => {
    const word = q.trim().toLowerCase();
    const found = (await complexes()).filter((c) =>
      `${c.name} ${c.address}`.toLowerCase().includes(word),
    );
    return { complexes: found.slice(0, 20) };
  },
  myStations,
  addMyStation,
  removeMyStation: async (id) =>
    save({ favorites: load().favorites.filter((f) => f.id !== id) }),
  subscribeMyStation: noAlerts,
  unsubscribeMyStation: async () => {},
  answerMyStationFeedback: async () => {},
  publicStation: async (statId) => {
    const s = await findStation(statId);
    if (!s) throw new ApiError(404, "충전소를 찾지 못했어요.");
    return { ...s, distance_km: 0 };
  },

  myRoutes: async () => {
    const { routes } = load();
    return {
      recent: routes
        .filter((r) => r.recent)
        .slice(0, MAX_RECENT)
        .map((r) => userRoute(r.id)),
      favorites: routes.filter((r) => r.favorite).map((r) => userRoute(r.id)),
    };
  },
  recordVisit: async (id) =>
    touchRoute(id, {
      recent: true,
      visits: userRoute(id).visit_count + 1,
      at: new Date().toISOString(),
    }),
  addFavorite: async (id) => touchRoute(id, { favorite: true }),
  removeFavorite: async (id) => void touchRoute(id, { favorite: false }),
  removeRecent: async (id) => void touchRoute(id, { recent: false }),
  enableFavoriteNotify: async (id) => ({ ...userRoute(id), deliverable: false }),
  disableFavoriteNotify: async () => {},

  settings: async () => ({ connector: load().connector }),
  saveSettings: async (connector) => {
    save({ connector });
    return { connector };
  },

  notifyStatus: async () => ({ subscribed: false, deliverable: false }),
  subscribeNotify: noAlerts,
  unsubscribeNotify: async () => {},

  // 지도 키만 서버에서 받는다. 못 받으면 공개 지도(map.ts)로 바뀐다
  kakaoKey: live.kakaoKey,
};
