/**
 * 앱인토스 SDK 호출을 한곳에 모은다.
 * 브라우저 개발 환경에서는 @apps-in-toss/devtools가 SDK를 mock한다.
 */
import {
  Accuracy,
  Analytics,
  Device,
  GetCurrentLocationPermissionError,
  requestNotificationAgreement,
  Share,
  User,
} from "@apps-in-toss/web-framework";

import config from "../../apps-in-toss.config";

export const APP_NAME = config.appName;

/** 콘솔에 등록한 '내 충전소 충전 완료 알림' 기능성 메시지 발송 코드(알림 동의문이 연결돼 있다) */
export const CHARGE_DONE_TEMPLATE = "chargeflow-charge-done";

export type AgreementOutcome =
  | { ok: true }
  | {
      ok: false;
      reason: "rejected" | "unsupported" | "failed";
      message?: string;
    };

/**
 * 충전 완료 알림을 켜기 전에 토스 알림 동의 화면을 띄운다.
 * 이미 동의한 사용자는 화면 없이 바로 결과가 온다.
 */
export function requestChargeDoneAgreement(
  allows: (
    type: "newAgreement" | "alreadyAgreed" | "agreementRejected",
  ) => boolean,
): Promise<AgreementOutcome> {
  return new Promise((resolve) => {
    try {
      if (!requestNotificationAgreement.isSupported()) {
        resolve({ ok: false, reason: "unsupported" });
        return;
      }
      let cleanup: (() => void) | null = null;
      const done = (r: AgreementOutcome) => {
        cleanup?.();
        resolve(r);
      };
      cleanup = requestNotificationAgreement({
        options: { templateCode: CHARGE_DONE_TEMPLATE },
        onEvent: ({ type }) =>
          done(allows(type) ? { ok: true } : { ok: false, reason: "rejected" }),
        onError: (error) => {
          const code = (error as { code?: string } | null)?.code;
          const message = (error as { message?: string } | null)?.message;
          if (code === "UNSUPPORTED_APP_VERSION")
            done({ ok: false, reason: "unsupported", message });
          else if (code === "TERMS_DISAGREED_MEMBER")
            done({ ok: false, reason: "rejected" });
          else done({ ok: false, reason: "failed" });
        },
      });
    } catch {
      resolve({ ok: false, reason: "failed" });
    }
  });
}

let anonKeyPromise: Promise<string | null> | null = null;
/** 식별키를 기다리는 최대 시간. 넘으면 키 없이 요청한다(모든 API 요청이 이 값을 기다리므로 화면이 멈추지 않게) */
const ANON_KEY_WAIT_MS = 1500;

/** 미니앱 전용 사용자 식별키(hash). 지원하지 않는 환경이거나 늦으면 null */
export function getAnonKey(): Promise<string | null> {
  const key = loadAnonKey();
  return Promise.race([
    key,
    new Promise<null>((resolve) =>
      setTimeout(() => resolve(null), ANON_KEY_WAIT_MS),
    ),
  ]);
}

function loadAnonKey(): Promise<string | null> {
  if (!anonKeyPromise) {
    anonKeyPromise = (async () => {
      try {
        const res = await User.getAnonymousKey();
        return res?.hash ?? null;
      } catch {
        return null;
      }
    })();
  }
  return anonKeyPromise;
}

export type LocationResult =
  | { ok: true; lat: number; lng: number }
  | { ok: false; reason: "denied" | "failed" };

/**
 * 현재 위치를 한 번 가져온다. 권한이 없으면 권한 요청 화면을 띄운다.
 * prompt가 false면 권한 요청 화면을 띄우지 않고 "denied"로 끝낸다 —
 * 앱을 열자마자 권한 창이 뜨거나 화면이 위치를 기다리며 멈추지 않게, 자동 조회는 이쪽을 쓴다.
 */
export async function getLocation(prompt = true): Promise<LocationResult> {
  const read = async (): Promise<LocationResult> => {
    const loc = await Device.getLocation({ accuracy: Accuracy.Balanced });
    return { ok: true, lat: loc.coords.latitude, lng: loc.coords.longitude };
  };

  try {
    return await read();
  } catch (error) {
    if (!(error instanceof GetCurrentLocationPermissionError)) {
      return { ok: false, reason: "failed" };
    }
  }
  if (!prompt) return { ok: false, reason: "denied" };

  try {
    const result = await Device.getLocation.openPermissionDialog();
    if (result !== "allowed") return { ok: false, reason: "denied" };
    return await read();
  } catch {
    return { ok: false, reason: "denied" };
  }
}

function bearing(lat1: number, lng1: number, lat2: number, lng2: number) {
  const r = Math.PI / 180;
  const y = Math.sin((lng2 - lng1) * r) * Math.cos(lat2 * r);
  const x =
    Math.cos(lat1 * r) * Math.sin(lat2 * r) -
    Math.sin(lat1 * r) * Math.cos(lat2 * r) * Math.cos((lng2 - lng1) * r);
  return ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360;
}

function distanceM(lat1: number, lng1: number, lat2: number, lng2: number) {
  const r = Math.PI / 180;
  const a =
    Math.sin(((lat2 - lat1) * r) / 2) ** 2 +
    Math.cos(lat1 * r) *
      Math.cos(lat2 * r) *
      Math.sin(((lng2 - lng1) * r) / 2) ** 2;
  return 6371000 * 2 * Math.asin(Math.sqrt(a));
}

const HEADING_SAMPLE_MS = 4000;
const MIN_MOVE_M = 40;

/**
 * 위치를 두 번 재서 진행 방향(방위각)을 구한다. 차가 움직이지 않으면 heading은 null.
 * 첫 위치가 나오면 onFirst로 먼저 알려 화면을 바로 채울 수 있게 한다.
 */
export type LocatedWithHeading =
  | { ok: true; lat: number; lng: number; heading: number | null }
  | { ok: false; reason: "denied" | "failed" };

export async function getLocationWithHeading(
  onFirst?: (lat: number, lng: number) => void,
  prompt = true,
): Promise<LocatedWithHeading> {
  const first = await getLocation(prompt);
  if (!first.ok) return first;
  onFirst?.(first.lat, first.lng);
  await new Promise((r) => setTimeout(r, HEADING_SAMPLE_MS));
  const second = await getLocation(false);
  if (!second.ok) return { ...first, heading: null };
  const moved = distanceM(first.lat, first.lng, second.lat, second.lng);
  const heading =
    moved >= MIN_MOVE_M
      ? bearing(first.lat, first.lng, second.lat, second.lng)
      : null;
  return { ...second, heading };
}

/** 휴게소 상세 화면 공유 */
export async function shareRestArea(id: number, name: string) {
  const link = await Share.createLink({
    path: `intoss://${APP_NAME}/rest-area/${id}`,
  });
  await Share.sendMessage({ message: `${name} 충전기 상황 확인하기\n${link}` });
}

export async function openExternal(url: string) {
  try {
    await Device.openURL(url);
  } catch {
    window.open(url, "_blank", "noopener");
  }
}

/** 카카오맵 길찾기 (앱이 있으면 앱, 없으면 웹) */
export function openDirections(
  name: string,
  lat: string | number,
  lng: string | number,
) {
  return openExternal(
    `https://map.kakao.com/link/to/${encodeURIComponent(name)},${lat},${lng}`,
  );
}

export function logScreen(
  name: string,
  params: Record<string, string | number> = {},
) {
  void Analytics.screen({ log_name: name, ...params })?.catch(() => {});
}

export function logClick(
  name: string,
  params: Record<string, string | number> = {},
) {
  void Analytics.click({ log_name: name, ...params })?.catch(() => {});
}
