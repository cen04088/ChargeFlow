import { afterEach, expect, test, vi } from "vitest";

import { Share, User } from "./sdk";

afterEach(() => vi.unstubAllGlobals());

test("웹 식별키는 web-으로 시작하고 저장해 둔 값을 다시 쓴다", async () => {
  const saved = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => saved.set(k, v),
  });
  const { hash } = await User.getAnonymousKey();
  expect(hash).toMatch(/^web-[0-9a-f]{32}$/);
  expect([...saved.values()]).toEqual([hash]);
  expect((await User.getAnonymousKey()).hash).toBe(hash);
});

test("공유 링크는 웹 버전의 같은 화면 주소다", async () => {
  vi.stubGlobal("location", { origin: "https://example.com" });
  expect(await Share.createLink({ path: "intoss://chargeflow/rest-area/7" })).toBe(
    `https://example.com${import.meta.env.BASE_URL}rest-area/7`,
  );
});
