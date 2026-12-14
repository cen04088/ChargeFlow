/**
 * 화면 사이에서 공유하는 작은 상태: 노선 목록(앱 실행 중 1회 조회)과 내 차 커넥터 설정.
 */
import { useEffect, useState, useSyncExternalStore } from "react";

import { api } from "../api/client";
import type { Connector, Highway, Speed } from "../api/types";

// ── 노선 목록 ──────────────────────────────────
let highwaysPromise: Promise<Highway[]> | null = null;

export function loadHighways() {
  if (!highwaysPromise) {
    highwaysPromise = api.highways().catch((e) => {
      highwaysPromise = null; // 다음에 다시 시도
      throw e;
    });
  }
  return highwaysPromise;
}

export function useHighways() {
  const [state, setState] = useState<{ data?: Highway[]; error?: Error }>({});
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    loadHighways().then(
      (data) => alive && setState({ data }),
      (error: Error) => alive && setState({ error }),
    );
    return () => {
      alive = false;
    };
  }, [attempt]);
  return {
    ...state,
    reload: () => {
      setState({});
      setAttempt((value) => value + 1);
    },
  };
}

// ── 내 차 커넥터 ───────────────────────────────
let connector: Connector = "";
let connectorLoaded = false;
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}

export function useConnector(): [Connector, (c: Connector) => Promise<void>] {
  const value = useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => connector,
  );

  useEffect(() => {
    if (connectorLoaded) return;
    connectorLoaded = true;
    api.settings().then(
      (res) => {
        connector = res.connector;
        emit();
      },
      () => {
        connectorLoaded = false;
      },
    );
  }, []);

  const save = async (next: Connector) => {
    const prev = connector;
    connector = next;
    emit();
    try {
      await api.saveSettings(next);
    } catch (e) {
      connector = prev;
      emit();
      throw e;
    }
  };
  return [value, save];
}

export const CONNECTOR_OPTIONS: { value: Connector; label: string }[] = [
  { value: "", label: "전체" },
  { value: "combo", label: "DC콤보" },
  { value: "chademo", label: "DC차데모" },
  { value: "ac3", label: "AC3상" },
  { value: "nacs", label: "NACS" },
];

export function connectorName(c: Connector | string) {
  return CONNECTOR_OPTIONS.find((o) => o.value === c)?.label ?? c;
}

// ── 최소 충전 출력(이 기기에만 저장) ─────────────────
export type MinPower = 0 | 100 | 200;

export const MIN_POWER_OPTIONS: { value: MinPower; label: string }[] = [
  { value: 0, label: "전체" },
  { value: 100, label: "100kW 이상" },
  { value: 200, label: "200kW 이상 초급속" },
];

const MIN_POWER_KEY = "nearby:minKw";

/** 저장된 값을 읽는다. 없거나 깨졌으면 0(전체) */
export function parseMinPower(raw: string | null): MinPower {
  return raw === "100" ? 100 : raw === "200" ? 200 : 0;
}

function readMinPower(): MinPower {
  try {
    return parseMinPower(localStorage.getItem(MIN_POWER_KEY));
  } catch {
    return 0;
  }
}

let minPower: MinPower = readMinPower();
const minPowerListeners = new Set<() => void>();

export function useMinPower(): [MinPower, (v: MinPower) => void] {
  const value = useSyncExternalStore(
    (l) => {
      minPowerListeners.add(l);
      return () => minPowerListeners.delete(l);
    },
    () => minPower,
  );
  const save = (next: MinPower) => {
    minPower = next;
    try {
      localStorage.setItem(MIN_POWER_KEY, String(next));
    } catch {
      // 저장 실패는 무시 — 이번 화면에서는 그대로 쓴다
    }
    minPowerListeners.forEach((l) => l());
  };
  return [value, save];
}

// ── 충전 속도 조건(전체·급속·완속, 이 기기에만 저장) ──────────
export const SPEED_OPTIONS: { value: Speed; label: string }[] = [
  { value: "all", label: "전체" },
  { value: "fast", label: "급속" },
  { value: "slow", label: "완속" },
];

const SPEED_KEY = "nearby:speed";

/** 저장된 값을 읽는다. 없거나 깨졌으면 급속 — 이전부터 쓰던 사람의 첫 화면이 바뀌지 않게 */
export function parseSpeed(raw: string | null): Speed {
  return raw === "all" || raw === "slow" ? raw : "fast";
}

let speed: Speed = (() => {
  try {
    return parseSpeed(localStorage.getItem(SPEED_KEY));
  } catch {
    return "fast";
  }
})();
const speedListeners = new Set<() => void>();

export function useSpeed(): [Speed, (v: Speed) => void] {
  const value = useSyncExternalStore(
    (l) => {
      speedListeners.add(l);
      return () => speedListeners.delete(l);
    },
    () => speed,
  );
  const save = (next: Speed) => {
    speed = next;
    try {
      localStorage.setItem(SPEED_KEY, next);
    } catch {
      // 저장 실패는 무시 — 이번 화면에서는 그대로 쓴다
    }
    speedListeners.forEach((l) => l());
  };
  return [value, save];
}

// ── 비개방(아파트·이용 제한) 충전소 함께 보기: 켜고 끄기, 이 기기에만 저장 ──────────
const RESTRICTED_KEY = "nearby:restricted";

/** 저장된 값이 "1"일 때만 켠다. 처음에는 꺼져 있다 */
export function parseShowRestricted(raw: string | null): boolean {
  return raw === "1";
}

let showRestricted = (() => {
  try {
    return parseShowRestricted(localStorage.getItem(RESTRICTED_KEY));
  } catch {
    return false;
  }
})();
const restrictedListeners = new Set<() => void>();

export function useShowRestricted(): [boolean, (v: boolean) => void] {
  const value = useSyncExternalStore(
    (l) => {
      restrictedListeners.add(l);
      return () => restrictedListeners.delete(l);
    },
    () => showRestricted,
  );
  const save = (next: boolean) => {
    showRestricted = next;
    try {
      localStorage.setItem(RESTRICTED_KEY, next ? "1" : "0");
    } catch {
      // 저장 실패는 무시 — 이번 화면에서는 그대로 쓴다
    }
    restrictedListeners.forEach((l) => l());
  };
  return [value, save];
}
