/** scripts/snapshot-demo.mjs가 저장한 데이터를 읽는다. 큰 파일은 필요할 때만 받는다 */
import type {
  BypassResponse,
  Highway,
  NearbyStation,
  NodeListResponse,
  PatternResponse,
  Speed,
} from "../api/types";

/** 거리는 찾는 위치마다 달라서 담지 않는다 */
export type DemoStation = Omit<NearbyStation, "distance_km">;

export interface DemoRestArea {
  near: BypassResponse;
  /** 30분 거리. near와 같으면 null */
  wide: BypassResponse | null;
  pattern: PatternResponse;
}

interface Base {
  takenAt: string;
  highways: Highway[];
  /** "노선 코드/방향" → 휴게소와 IC */
  nodes: Record<string, NodeListResponse>;
}

const base = Object.values(
  import.meta.glob<Base>("./demo/base.json", { eager: true, import: "default" }),
)[0];
export const { takenAt, highways, nodes } = base;

const stationFiles = import.meta.glob<DemoStation[]>("./demo/stations-*.json", {
  import: "default",
});
export const loadStations = (speed: Speed) =>
  stationFiles[`./demo/stations-${speed}.json`]();

const restAreaFiles = import.meta.glob<DemoRestArea>("./demo/rest-area/*.json", {
  import: "default",
});
export const loadRestArea = (id: number) =>
  restAreaFiles[`./demo/rest-area/${id}.json`]?.();
