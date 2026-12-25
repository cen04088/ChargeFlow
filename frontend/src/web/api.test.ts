import { expect, test } from "vitest";

import { REGIONS } from "../lib/nearby";
import { api } from "./api";

test("모든 지역에 기본 조건(급속)과 완속으로 보여 줄 충전소가 있다", async () => {
  for (const r of REGIONS) {
    for (const speed of ["fast", "slow"] as const) {
      const { stations } = await api.nearbyStations(r.lat, r.lng, "", 0, speed);
      expect(stations.length, `${r.name} ${speed}`).toBeGreaterThan(0);
      expect(stations.some((s) => s.restricted)).toBe(false);
    }
  }
});

test("담지 않은 지역은 이유를 알려 준다", async () => {
  await expect(api.nearbyStations(37.24, 131.87, "", 0, "fast")).rejects.toThrow("전시용");
});

test("노선 목록의 모든 휴게소에 상세 데이터가 있다", async () => {
  for (const h of await api.highways()) {
    for (const d of ["UP", "DOWN"] as const) {
      for (const n of (await api.nodes(h.code, d)).nodes) {
        const b = await api.bypass(n.id, 30);
        expect(b.target_rest_area.id).toBe(n.id);
        expect((await api.pattern(n.id)).node_id).toBe(n.id);
      }
    }
  }
});

test("내 충전소에 담고 뺀다. 알림은 받을 수 없다", async () => {
  const [home] = (await api.searchComplexes("아파트")).complexes;
  const added = await api.addMyStation("complex", home.address, true);
  expect(added.favorites).toHaveLength(1);
  expect(added.favorites[0]).toMatchObject({ name: home.name, notify: { deliverable: false } });
  expect(added.favorites[0].status!.matched).toBe(home.charger_count);
  await api.removeMyStation(added.favorites[0].id);
  expect((await api.myStations()).favorites).toEqual([]);
});

test("기본 화면에 보이는 충전소는 모두 담을 수 있다", async () => {
  const { stations } = await api.nearbyStations(37.5665, 126.978, "", 0, "fast");
  for (const s of stations) {
    const mine = await api.addMyStation("station", s.stat_id);
    expect(mine.favorites.map((f) => f.ref)).toContain(s.stat_id);
    expect((await api.publicStation(s.stat_id)).name).toBe(s.name);
    await api.removeMyStation(mine.favorites[0].id);
  }
});

test("휴게소 즐겨찾기와 최근 기록을 따로 지운다", async () => {
  const [ra] = (await api.nearest(37.2, 127.1, null, 1)).stations;
  await api.recordVisit(ra.id);
  await api.addFavorite(ra.id);
  await api.removeRecent(ra.id);
  const mine = await api.myRoutes();
  expect(mine.recent).toEqual([]);
  expect(mine.favorites.map((r) => r.ra_node_id)).toEqual([ra.id]);
});
