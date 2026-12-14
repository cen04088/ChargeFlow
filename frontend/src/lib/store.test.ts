import { expect, test } from "vitest";

import { parseShowRestricted, parseSpeed } from "./store";

test("저장된 속도가 없거나 깨졌으면 급속(이전 화면과 같게)", () => {
  expect(parseSpeed("all")).toBe("all");
  expect(parseSpeed("slow")).toBe("slow");
  expect(parseSpeed(null)).toBe("fast");
  expect(parseSpeed("turbo")).toBe("fast");
});

test("비개방 함께 보기는 저장된 값이 \"1\"일 때만 켠다", () => {
  expect(parseShowRestricted("1")).toBe(true);
  expect(parseShowRestricted(null)).toBe(false);
  expect(parseShowRestricted("closed")).toBe(false);
});
