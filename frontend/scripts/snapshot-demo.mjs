// 웹 전시용 데이터를 새로 받는다: node scripts/snapshot-demo.mjs
// 운영 API를 읽기만 하고 src/web/demo에 저장한다.
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const API = "https://chargeflow-api.vercel.app/api/v1";
const OUT = new URL("../src/web/demo/", import.meta.url);
const PARALLEL = 4;
/** 지역 중심에서 동서남북으로 한 번 더 받는 거리(도). 약 3km */
const STEP = 0.03;

async function get(path, body) {
  for (let left = 3; ; left--) {
    try {
      const res = await fetch(API + path, {
        method: body ? "POST" : "GET",
        headers: { "Content-Type": "application/json" },
        body: body && JSON.stringify(body),
        signal: AbortSignal.timeout(20_000),
      });
      if (!res.ok) throw new Error(`${res.status} ${path}`);
      return await res.json();
    } catch (e) {
      if (left <= 1) throw e;
      await new Promise((r) => setTimeout(r, 1500));
    }
  }
}

async function each(items, work) {
  const queue = [...items];
  await Promise.all(
    Array.from({ length: PARALLEL }, async () => {
      while (queue.length) await work(queue.shift());
    }),
  );
}

const source = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const pairs = (text, re) => [...text.matchAll(re)].map((m) => [+m[1], +m[2]]);
const regions = pairs(
  source("../src/lib/nearby.ts"),
  /\{ name: "[^"]+", lat: ([\d.]+), lng: ([\d.]+) \}/g,
);
const places = pairs(
  source("../src/web/demoPlaces.ts"),
  /\["[^"]+", "[^"]+", ([\d.]+), ([\d.]+)\]/g,
);
if (!regions.length || !places.length) throw new Error("좌표 목록을 읽지 못했다");

const takenAt = new Date().toISOString();
const highways = await get("/highways/");
const nodes = {};
await each(
  highways.flatMap((h) => ["UP", "DOWN"].map((d) => [h.code, d])),
  async ([code, d]) => {
    nodes[`${code}/${d}`] = await get(`/highways/${code}/nodes/?direction=${d}&type=ALL`);
  },
);

const points = [
  ...regions.flatMap(([a, b]) => [
    [a, b],
    [a + STEP, b],
    [a - STEP, b],
    [a, b + STEP],
    [a, b - STEP],
  ]),
  ...places,
];
const stations = { all: new Map(), fast: new Map(), slow: new Map() };
await each(
  points.flatMap((p) => Object.keys(stations).map((speed) => [p, speed])),
  async ([[lat, lng], speed]) => {
    const r = await get("/stations/nearby/", {
      lat: +lat.toFixed(4),
      lng: +lng.toFixed(4),
      connector: "",
      speed,
      restricted: true,
    });
    for (const { distance_km: _, ...s } of r.stations) stations[speed].set(s.stat_id, s);
  },
);

const restAreas = Object.values(nodes).flatMap((n) =>
  n.nodes.filter((x) => x.node_type === "RA").map((x) => x.id),
);
const details = new Map();
await each(restAreas, async (id) => {
  const near = await get(`/nodes/${id}/bypass-stations/?max_minutes=15`);
  const wide = await get(`/nodes/${id}/bypass-stations/?max_minutes=30`);
  // 넓혀도 같으면 한 번만 담는다
  const same = JSON.stringify(near) === JSON.stringify(wide);
  details.set(id, { near, wide: same ? null : wide, pattern: await get(`/nodes/${id}/pattern/`) });
});

// 모두 받은 뒤에만 이전 데이터를 바꾼다
rmSync(OUT, { recursive: true, force: true });
mkdirSync(new URL("rest-area/", OUT), { recursive: true });
const save = (name, data) => writeFileSync(new URL(name, OUT), JSON.stringify(data) + "\n");
save("base.json", { takenAt, highways, nodes });
for (const [speed, m] of Object.entries(stations)) save(`stations-${speed}.json`, [...m.values()]);
for (const [id, d] of details) save(`rest-area/${id}.json`, d);
console.log(
  fileURLToPath(OUT),
  takenAt,
  `노선 ${highways.length} · 휴게소 ${details.size}`,
  Object.entries(stations).map(([k, m]) => `${k} ${m.size}`),
);
