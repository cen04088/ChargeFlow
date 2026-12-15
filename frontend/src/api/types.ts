export type Direction = "UP" | "DOWN";

export type CongestionLevel =
  "smooth" | "normal" | "busy" | "jammed" | "unavailable" | "unknown";

export interface Congestion {
  level: CongestionLevel;
  label: string;
  color: string;
  available: number | null;
  charging: number | null;
  offline: number | null;
  total: number | null;
  turnover_30m: number | null;
  checked_at: string | null;
}

export interface Highway {
  id: number;
  code: string;
  name: string;
  total_distance_km: number | null;
  start_name: string;
  end_name: string;
  down_label: string;
  up_label: string;
}

export type Connector = "" | "combo" | "chademo" | "ac3" | "nacs";

export interface Forecast {
  hours_ahead: number;
  at: string;
  probability: number | null;
  label: "높음" | "보통" | "낮음" | null;
  based_on_history: boolean;
}

export interface Decision {
  wait_minutes: number | null;
  prediction: Forecast[];
}

export interface PatternResponse {
  node_id: number;
  weekday: number;
  hours: { hour: number; waiting_rate: number | null; samples: number }[];
  has_pattern: boolean;
  prediction: Forecast[];
}

export interface TripStop {
  id: number;
  name: string;
  km_from_start: number;
  eta_minutes: number;
  congestion: Congestion;
  forecast: Forecast | null;
}

export interface TripResponse {
  highway: string;
  direction: Direction;
  from: { id: number; name: string };
  to: { id: number; name: string };
  total_km: number;
  stops: TripStop[];
}

export interface HighwayNode {
  id: number;
  sequence: number;
  node_type: "IC" | "RA";
  name: string;
  latitude: string;
  longitude: string;
  distance_from_start_km: number;
  congestion?: Congestion;
}

export interface NodeListResponse {
  highway: string;
  direction: Direction;
  nodes: HighwayNode[];
}

export interface NearbyResponse {
  direction_matched: boolean;
  stations: NearbyRestArea[];
}

export interface NearbyRestArea {
  id: number;
  name: string;
  highway_code: string;
  highway_name: string;
  direction: Direction;
  latitude: string;
  longitude: string;
  distance_km: number;
  congestion: Congestion;
}

export interface UserRoute {
  ra_node_id: number;
  name: string;
  highway_code: string;
  highway_name: string;
  direction: Direction;
  is_favorite: boolean;
  notify_enabled: boolean;
  visit_count: number;
  last_used_at: string;
  congestion: Congestion;
}

export interface UserRoutesResponse {
  recent: UserRoute[];
  favorites: UserRoute[];
}

export type PlaceType = "mart" | "gas_station" | "hotel" | "public" | "etc";

export interface BypassStation {
  id: number;
  name: string;
  address: string;
  place_type: PlaceType;
  latitude: string;
  longitude: string;
  power_kw: number | null;
  connector_type: string;
  charger_count: number;
  operator: string;
  open_hours: string;
  distance_km: number;
  drive_minutes: number;
  route_memo: string;
  is_recommended: boolean;
  is_estimated: boolean;
  kakao_place_id: string;
  connectors: Exclude<Connector, "">[];
  realtime: { available: number; total: number; checked_at: string } | null;
  detour_extra_minutes: number;
}

export interface BypassIC {
  id: number;
  name: string;
  latitude: string;
  longitude: string;
  distance_from_start_km: number;
  stations: BypassStation[];
}

export interface BypassResponse {
  target_rest_area: {
    id: number;
    name: string;
    highway_code: string;
    highway_name: string;
    direction: Direction;
    latitude: string;
    longitude: string;
  };
  congestion: Congestion;
  decision: Decision;
  previous_ic: BypassIC | null;
  next_ic: BypassIC | null;
}

export interface NotifySubscription {
  subscribed: boolean;
  rest_area?: string;
  deliverable?: boolean;
}

/** unknown: 최근 상태 보고가 없는 비개방 충전소 */
export type NearbyState = "available" | "full" | "unavailable" | "unknown";

/** 주변 검색의 충전 속도 조건 */
export type Speed = "all" | "fast" | "slow";

export interface NearbyStation {
  id: number;
  stat_id: string;
  name: string;
  address: string;
  latitude: string;
  longitude: string;
  distance_km: number;
  power_kw: number;
  operator: string;
  open_hours: string;
  connectors: Exclude<Connector, "">[];
  available: number;
  charging: number;
  offline: number;
  total: number;
  state: NearbyState;
  /** 급속 충전기가 한 대라도 있으면 fast */
  speed: "fast" | "slow";
  /** 공동주택이거나 이용 제한 — 입주민·관계자만 쓸 수 있을 수 있다(지도에서 노란 점선 테두리) */
  restricted: boolean;
  checked_at: string | null;
}

export interface NearbyStationsResponse {
  radius_km: number;
  fetched_at: string;
  stations: NearbyStation[];
  /** 결과가 비었을 때만 의미: 서버가 충전 상태 정보를 받지 못하고 있다 */
  feed_stale: boolean;
}

/** 아파트 충전기 찾기 결과 한 줄 — 같은 주소의 공동주택 충전소 묶음 */
export interface ComplexCandidate {
  address: string;
  name: string;
  latitude: string;
  longitude: string;
  stat_ids: string[];
  station_count: number;
  charger_count: number;
  slow_count: number;
}

/** 내 충전소 빈 대수 — 내 차 설정(커넥터·최소 출력)에 맞는 충전기만 센다 */
export interface FavoriteStatus {
  available: number;
  charging: number;
  offline: number;
  /** 하루 넘게 상태 보고가 없는 대수 */
  unknown: number;
  /** 상태를 확인한 대수(분모) */
  total: number;
  /** 내 차에 맞는 충전기 수. 0이면 맞는 충전기가 없다 */
  matched: number;
}

export type FavoriteKind = "station" | "complex";

export interface Favorite {
  id: number;
  kind: FavoriteKind;
  /** station: stat_id, complex: 단지 주소 */
  ref: string;
  name: string;
  address: string;
  latitude: string | null;
  longitude: string | null;
  /** 충전소가 사라졌거나 상태를 판정할 수 없으면 null */
  status: FavoriteStatus | null;
  notify: { active: boolean; deliverable: boolean };
}

export interface FavoritesResponse {
  favorites: Favorite[];
  pending_feedback: { id: number; notified_at: string; name: string } | null;
  max: number;
}
