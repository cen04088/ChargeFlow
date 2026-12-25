/* eslint-disable @typescript-eslint/no-unused-vars -- SDK와 같은 인자를 받기만 한다 */
/**
 * 웹 버전에서 @apps-in-toss/web-framework 대신 쓰는 브라우저 구현.
 * 앱에서 쓰는 이름과 모양만 맞춘다. 토스 앱이 있어야 하는 알림은 지원하지 않는다.
 */
import { showToast } from "./toast";

const KEY = "chargeflow:web-key";
const APP_SCHEME = "intoss://chargeflow";
const LOCATION_OPTIONS = { timeout: 10_000, maximumAge: 30_000 };

/** apps-in-toss.config.ts용 */
export const defineConfig = <T>(config: T): T => config;

export const Accuracy = { Balanced: 3 } as const;

export const Analytics = {
  screen: (_: object): Promise<void> => Promise.resolve(),
  click: (_: object): Promise<void> => Promise.resolve(),
};

let memoryKey: string | null = null;

/** 이 브라우저의 식별키. "web-"으로 시작하면 서버가 토스 사용자와 구분한다 */
function webKey(): string {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved) return saved;
  } catch {
    // 저장소를 못 쓰면 이번 방문 동안만 유지한다
  }
  if (!memoryKey) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    memoryKey =
      "web-" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    try {
      localStorage.setItem(KEY, memoryKey);
    } catch {
      // 위와 같다
    }
  }
  return memoryKey;
}

export const User = {
  getAnonymousKey: async () => ({ hash: webKey() }),
};

export class GetCurrentLocationPermissionError extends Error {}

/** 이번 방문에서 허용했다. 한 번만 허용하는 브라우저는 권한 상태가 계속 "prompt"다 */
let allowed = false;

function currentPosition(): Promise<GeolocationPosition> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("geolocation unsupported"));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (p) => {
        allowed = true;
        resolve(p);
      },
      (e) =>
        reject(
          e.code === e.PERMISSION_DENIED
            ? new GetCurrentLocationPermissionError(e.message)
            : new Error(e.message),
        ),
      LOCATION_OPTIONS,
    );
  });
}

/** 권한을 아직 정하지 않았으면 브라우저 창을 띄우지 않고 권한 오류로 끝낸다(자동 조회가 창을 띄우지 않게) */
async function readLocation(_: object) {
  if (!allowed) {
    const state = await navigator.permissions
      ?.query({ name: "geolocation" })
      .then((s) => s.state)
      .catch(() => "prompt" as const);
    if (state !== "granted") throw new GetCurrentLocationPermissionError();
  }
  return currentPosition();
}

export const Device = {
  getLocation: Object.assign(readLocation, {
    openPermissionDialog: async (): Promise<"allowed" | "denied"> => {
      try {
        await currentPosition();
        return "allowed";
      } catch (e) {
        if (e instanceof GetCurrentLocationPermissionError) return "denied";
        throw e;
      }
    },
  }),
  openURL: async (url: string) => {
    window.open(url, "_blank", "noopener");
  },
};

export const Share = {
  /** intoss://chargeflow/경로 → 이 웹 버전의 같은 화면 주소 */
  createLink: async ({ path }: { path: string }) =>
    new URL(
      import.meta.env.BASE_URL + path.slice(APP_SCHEME.length).replace(/^\//, ""),
      location.origin,
    ).href,
  sendMessage: async ({ message }: { message: string }) => {
    if (navigator.share) {
      try {
        await navigator.share({ text: message });
      } catch (e) {
        if (!(e instanceof DOMException && e.name === "AbortError")) throw e;
      }
      return;
    }
    await navigator.clipboard.writeText(message);
    showToast("링크를 복사했어요");
  },
};

interface AgreementRequest {
  options: { templateCode: string };
  onEvent: (e: {
    type: "newAgreement" | "alreadyAgreed" | "agreementRejected";
  }) => void;
  onError: (e: unknown) => void;
}

/** 알림은 토스 앱에서만 받을 수 있다 */
export const requestNotificationAgreement = Object.assign(
  (_: AgreementRequest): (() => void) => () => {},
  { isSupported: () => false },
);

export const Notification = { requestAgreement: requestNotificationAgreement };
