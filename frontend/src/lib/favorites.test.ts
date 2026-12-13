import { expect, test } from "vitest";

import type { Favorite, FavoriteStatus } from "../api/types";
import {
  agreementAllowsNotify,
  canNotify,
  cardAddress,
  canSearch,
  chargerSlots,
  complexCaption,
  favoriteCountText,
  favoritePinText,
  favoriteStatIds,
  focusState,
  notifyBellLabel,
  notifyButtonState,
} from "./favorites";

const st = (o: Partial<FavoriteStatus> = {}): FavoriteStatus => ({
  available: 0, charging: 0, offline: 0, unknown: 0, total: 0, matched: 0, ...o,
});
const fav = (o: Partial<Favorite> = {}): Favorite => ({
  id: 1, kind: "station", ref: "PB1", name: "공영주차장", address: "", latitude: "37.5", longitude: "127",
  status: st({ available: 1, total: 1, matched: 1 }), notify: { active: false, deliverable: true }, ...o,
});

test("내 충전소 빈 대수 문구", () => {
  expect(favoriteCountText(null)).toBe("상태 확인 필요");
  expect(favoriteCountText(st({ matched: 0 }))).toBe("내 차 설정에 맞는 충전기가 없어요");
  expect(favoriteCountText(st({ charging: 6, total: 6, matched: 6 }))).toBe("0 / 6대 비어 있음");
  expect(favoriteCountText(st({ charging: 1, total: 1, unknown: 5, matched: 6 }))).toBe(
    "0 / 1대 비어 있음 · 확인 안 됨 5대",
  );
});

test("별 핀 글자", () => {
  expect(favoritePinText(null)).toBe("");
  expect(favoritePinText(st({ matched: 0 }))).toBe("");
  expect(favoritePinText(st({ available: 2, charging: 4, total: 6, matched: 6 }))).toBe("2대");
});

test("즐겨찾기 stat_id 집합은 공용 충전소만", () => {
  const ids = favoriteStatIds([fav(), fav({ id: 2, kind: "complex", ref: "경기 파주시 운정로 1" })]);
  expect([...ids]).toEqual(["PB1"]);
});

test("알림을 켤 수 있는가", () => {
  expect(canNotify(fav())).toBe(true);
  expect(canNotify(fav({ status: null }))).toBe(true);
  expect(canNotify(fav({ status: st({ matched: 0 }) }))).toBe(false);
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

test("충전기 칸: 빈 칸 → 충전 중 → 고장 → 확인 안 됨 순서, 많으면 자른다", () => {
  expect(chargerSlots({ available: 1, charging: 2, offline: 1, unknown: 1 })).toEqual({
    slots: ["open", "busy", "busy", "off", "unknown"],
    more: 0,
  });
  expect(chargerSlots(null)).toEqual({ slots: [], more: 0 });
  const many = chargerSlots({ available: 30, charging: 10, offline: 0 });
  expect(many.slots).toHaveLength(24);
  expect(many.more).toBe(16);
});

test("지도에서 보기: 공용 충전소는 상세까지, 좌표 없으면 null", () => {
  expect(focusState(fav())).toEqual({ center: { lat: 37.5, lng: 127 }, label: "공영주차장", focusStatId: "PB1" });
  expect(focusState(fav({ kind: "complex", ref: "주소" }))).toEqual({ center: { lat: 37.5, lng: 127 }, label: "공영주차장" });
  expect(focusState(fav({ latitude: null }))).toBeNull();
});

test("종 버튼 이름은 지금 상태에서 누르면 일어날 일을 말한다", () => {
  expect(notifyBellLabel("subscribed")).toBe("충전 완료 알림 끄기");
  expect(notifyBellLabel("subscribe")).toBe("충전 완료 알림 켜기");
  expect(notifyBellLabel("toss-only")).toBe("충전 완료 알림 켜기");
});

test("이름을 되풀이할 뿐인 주소는 카드에 보이지 않는다", () => {
  expect(cardAddress("을지로 초급속", "서울 중구 을지로 초급속")).toBeNull();
  expect(cardAddress("운정 공영주차장", "경기 파주시 운정로 9")).toBe("경기 파주시 운정로 9");
  expect(cardAddress("운정 OO아파트", "")).toBeNull();
  expect(cardAddress("명동 완속", " 서울 중구 명동완속 ")).toBeNull();
});

test("알림 동의 결과: 동의했거나 이미 동의한 경우만 알림을 켠다", () => {
  expect(agreementAllowsNotify("newAgreement")).toBe(true);
  expect(agreementAllowsNotify("alreadyAgreed")).toBe(true);
  expect(agreementAllowsNotify("agreementRejected")).toBe(false);
});
