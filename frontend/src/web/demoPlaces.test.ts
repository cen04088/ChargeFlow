import { expect, test } from "vitest";

import { searchDemoPlaces } from "./demoPlaces";

test("이름이나 지역으로 찾고 띄어쓰기는 무시한다", () => {
  expect(searchDemoPlaces("강남").map((p) => p.place_name)).toEqual(["강남역"]);
  expect(searchDemoPlaces("전주 한옥 마을")).toHaveLength(1);
  expect(searchDemoPlaces("부산 ").map((p) => p.place_name)).toContain("서면역");
  expect(searchDemoPlaces("없는곳")).toEqual([]);
});
