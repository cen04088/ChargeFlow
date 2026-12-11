import {
  Button,
  SearchField,
  Skeleton,
  useDialog,
  useToast,
} from "@toss/tds-mobile";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../api/client";
import type { ComplexCandidate, HomeComplex } from "../api/types";
import { ErrorState } from "../components/ErrorState";
import { ModeTabLabel, ModeTabs } from "../components/ModeTabs";
import { canSearch, complexCaption } from "../lib/home";
import { logClick, logScreen } from "../lib/toss";

const DEBOUNCE_MS = 300;

type Search =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; complexes: ComplexCandidate[] }
  | { kind: "error" };

/** 지도 화면을 이 단지 중심으로 연다 */
export interface HomeCenterState {
  center: { lat: number; lng: number };
}

function centerState(lat: string | null, lng: string | null): HomeCenterState | null {
  const la = Number(lat);
  const ln = Number(lng);
  if (lat == null || lng == null || !Number.isFinite(la) || !Number.isFinite(ln)) return null;
  return { center: { lat: la, lng: ln } };
}

export default function HomeComplexPage() {
  const navigate = useNavigate();
  const { openToast } = useToast();
  const { openConfirm } = useDialog();

  /** undefined: 아직 모름 */
  const [home, setHome] = useState<HomeComplex | null | undefined>(undefined);
  const [loadError, setLoadError] = useState<Error | null>(null);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState<Search>({ kind: "idle" });
  const [saving, setSaving] = useState<string | null>(null);
  const seq = useRef(0);

  const load = () => {
    setLoadError(null);
    api.myHome().then(
      (r) => setHome(r.complex),
      (e: Error) => setLoadError(e),
    );
  };

  useEffect(() => {
    logScreen("home_complex");
    load();
  }, []);

  useEffect(() => {
    const id = ++seq.current;
    if (!canSearch(query)) {
      setSearch({ kind: "idle" });
      return;
    }
    setSearch({ kind: "loading" });
    const timer = setTimeout(() => {
      api.searchComplexes(query).then(
        (r) => id === seq.current && setSearch({ kind: "done", complexes: r.complexes }),
        () => id === seq.current && setSearch({ kind: "error" }),
      );
    }, DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [query]);

  const pick = async (c: ComplexCandidate) => {
    if (saving) return;
    logClick("home_complex_register", { stations: c.station_count });
    setSaving(c.address);
    try {
      const r = await api.registerHome(c.address);
      const state =
        centerState(r.complex?.latitude ?? null, r.complex?.longitude ?? null) ??
        centerState(c.latitude, c.longitude);
      navigate("/", { state });
    } catch (e) {
      openToast(e instanceof Error ? e.message : "잠시 후 다시 시도해 주세요");
      setSaving(null);
    }
  };

  const remove = async () => {
    const ok = await openConfirm({
      title: "우리 단지 등록을 지울까요?",
      description: "저장된 단지와 알림 신청이 함께 지워져요.",
      confirmButton: "지우기",
      cancelButton: "취소",
    });
    if (!ok) return;
    logClick("home_complex_delete");
    try {
      await api.deleteHome();
      setHome(null);
      openToast("우리 단지 등록을 지웠어요");
    } catch (e) {
      openToast(e instanceof Error ? e.message : "잠시 후 다시 시도해 주세요");
    }
  };

  const openOnMap = () => {
    if (!home) return;
    navigate("/", { state: centerState(home.latitude, home.longitude) });
  };

  return (
    <main className="page">
      <div className="nearby-intro">
        <h1 className="sr-only">우리 단지</h1>
        <ModeTabs
          current="home"
          links={{
            nearby: (
              <Link to="/" className="mode-tab press">
                <ModeTabLabel mode="nearby" />
              </Link>
            ),
            highway: (
              <Link to="/highways" className="mode-tab press">
                <ModeTabLabel mode="highway" />
              </Link>
            ),
          }}
        />
      </div>

      <div className="home-page">
        {loadError ? (
          <ErrorState error={loadError} onRetry={load} />
        ) : home === undefined ? (
          <Skeleton pattern="listOnly" repeatLastItemCount={1} />
        ) : (
          home && (
            <section className="home-current" aria-labelledby="home-current-title">
              <p className="home-current__label">지금 등록된 단지</p>
              <h2 className="home-current__name" id="home-current-title">
                {home.name}
              </h2>
              <p className="home-current__addr">{home.address}</p>
              <div className="home-current__actions">
                <Button size="large" display="full" onClick={openOnMap}>
                  지도에서 보기
                </Button>
                <Button size="large" variant="weak" display="full" onClick={remove}>
                  등록 지우기
                </Button>
              </div>
            </section>
          )
        )}

        <section className="home-search" aria-labelledby="home-search-title">
          <h2 className="home-search__title" id="home-search-title">
            {home ? "다른 단지로 바꾸기" : "우리 단지 찾기"}
          </h2>
          <p className="home-search__desc">
            단지 충전기에 빈자리가 있는지 보여 드리고, 충전이 끝나면 알려 드려요.
          </p>
          <SearchField
            placeholder="아파트 이름이나 주소"
            aria-label="아파트 이름이나 주소로 찾기"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onDeleteClick={() => setQuery("")}
          />
          <div aria-live="polite">
            {search.kind === "loading" && <p className="place-search__note">찾고 있어요</p>}
            {search.kind === "error" && (
              <p className="place-search__note">찾지 못했어요. 잠시 후 다시 시도해 주세요.</p>
            )}
            {search.kind === "done" && search.complexes.length === 0 && (
              <p className="place-search__note">
                충전기가 등록된 단지를 찾지 못했어요. 다른 이름이나 도로명 주소로 찾아 보세요.
              </p>
            )}
          </div>
          {search.kind === "done" && search.complexes.length > 0 && (
            <ul className="place-search__list">
              {search.complexes.map((c) => (
                <li key={c.address}>
                  <button
                    type="button"
                    className="place-search__item press"
                    aria-busy={saving === c.address}
                    disabled={saving != null}
                    onClick={() => void pick(c)}
                  >
                    <span className="place-search__name">{c.name}</span>
                    <span className="place-search__addr">{c.address}</span>
                    <span className="place-search__addr">{complexCaption(c)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <p className="home-search__privacy">
            등록한 단지는 알림을 보내기 위해 저장돼요. 언제든 지울 수 있어요.
          </p>
        </section>
      </div>
    </main>
  );
}
