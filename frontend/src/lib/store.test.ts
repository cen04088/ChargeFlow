import { expect, test } from "vitest";

import { parseSpeed } from "./store";

test("저장된 속도 값이 깨졌으면 전체", () => {
  expect(parseSpeed("fast")).toBe("fast");
  expect(parseSpeed("slow")).toBe("slow");
  expect(parseSpeed(null)).toBe("all");
  expect(parseSpeed("turbo")).toBe("all");
});
