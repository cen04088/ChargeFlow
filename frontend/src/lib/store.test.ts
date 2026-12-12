import { expect, test } from "vitest";

import { parseSpeed } from "./store";

test("저장된 속도가 없거나 깨졌으면 급속(이전 화면과 같게)", () => {
  expect(parseSpeed("all")).toBe("all");
  expect(parseSpeed("slow")).toBe("slow");
  expect(parseSpeed(null)).toBe("fast");
  expect(parseSpeed("turbo")).toBe("fast");
});
