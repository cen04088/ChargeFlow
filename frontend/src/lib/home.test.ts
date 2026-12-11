import { expect, test } from "vitest";

import { canSearch, complexCaption, homePinText, homeCountText, notifyButtonState } from "./home";

test("단지 빈 대수 문구", () => {
  expect(homeCountText(null)).toBe("상태 확인 필요");
  expect(
    homeCountText({ available: 0, charging: 6, offline: 0, total: 6, state: "full", checked_at: "" }),
  ).toBe("0 / 6대 비어 있음");
});

test("단지 검색은 다듬어서 2글자부터", () => {
  expect(canSearch(" 운 ")).toBe(false);
  expect(canSearch("")).toBe(false);
  expect(canSearch("운정")).toBe(true);
});

test("단지 후보 둘째 줄", () => {
  expect(complexCaption({ slow_count: 6, charger_count: 8, station_count: 2 })).toBe(
    "완속 6대 · 충전기 8대 · 충전소 2곳",
  );
  expect(complexCaption({ slow_count: 3, charger_count: 3, station_count: 1 })).toBe("완속 3대");
});

test("알림 버튼 상태", () => {
  expect(notifyButtonState({ active: false, deliverable: false })).toBe("toss-only");
  expect(notifyButtonState({ active: true, deliverable: false })).toBe("toss-only");
  expect(notifyButtonState({ active: true, deliverable: true })).toBe("subscribed");
  expect(notifyButtonState({ active: false, deliverable: true })).toBe("subscribe");
});

test("단지 핀 글자", () => {
  expect(homePinText(null)).toBe("우리 단지");
  expect(
    homePinText({ available: 2, charging: 4, offline: 0, total: 6, state: "available", checked_at: "" }),
  ).toBe("우리 단지 2대");
});
