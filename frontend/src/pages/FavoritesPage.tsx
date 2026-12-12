import {
  Button,
  ConfirmDialog,
  SearchField,
  Skeleton,
  useDialog,
  useToast,
} from "@toss/tds-mobile";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../api/client";
import type { ComplexCandidate, Favorite, FavoritesResponse } from "../api/types";
import { ErrorState } from "../components/ErrorState";
import { FavoriteCard } from "../components/FavoriteCard";
import { ModeTabLabel, ModeTabs } from "../components/ModeTabs";
import { canSearch, complexCaption, focusState } from "../lib/favorites";
import { useMinPower } from "../lib/store";
import { logClick, logScreen } from "../lib/toss";

const DEBOUNCE_MS = 300;

type Search =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; complexes: ComplexCandidate[] }
  | { kind: "error" };

export default function FavoritesPage() {
  const navigate = useNavigate();
  const { openToast } = useToast();
  const { openConfirm } = useDialog();
  const [minKw] = useMinPower();

  /** undefined: 아직 모름 */
  const [data, setData] = useState<FavoritesResponse | undefined>(undefined);
  const [loadError, setLoadError] = useState<Error | null>(null);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState<Search>({ kind: "idle" });
  const [saving, setSaving] = useState<string | null>(null);
  const seq = useRef(0);
  const feedbackAsked = useRef(false);

  const load = useCallback(() => {
    setLoadError(null);
    api.myStations(minKw).then(setData, (e: Error) => setLoadError(e));
  }, [minKw]);

  useEffect(() => {
    logScreen("favorites");
  }, []);

  // 처음, 그리고 화면으로 돌아올 때마다 새로 받는다
  useEffect(() => {
    load();
    const onShow = () => document.visibilityState === "visible" && load();
    document.addEventListener("visibilitychange", onShow);
    return () => document.removeEventListener("visibilitychange", onShow);
  }, [load]);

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

  // 알림을 받은 뒤 이 화면을 열면 "실제로 자리가 있었나요?"를 한 번 묻는다.
  // 버튼을 눌렀을 때만 기록한다(닫기·뒤로가기는 답이 아니다)
  const pending = data?.pending_feedback ?? null;
  useEffect(() => {
    if (pending == null || feedbackAsked.current) return;
    feedbackAsked.current = true;
    let saidNo = false;
    void openConfirm({
      title: "실제로 자리가 있었나요?",
      description: `${pending.name}에서 충전이 끝났다는 알림을 받았어요. 알려 주시면 알림을 더 정확하게 다듬을게요.`,
      confirmButton: "있었어요",
      cancelButton: (
        <ConfirmDialog.CancelButton onClick={() => (saidNo = true)}>없었어요</ConfirmDialog.CancelButton>
      ),
    }).then((hadSpot) => {
      if (!hadSpot && !saidNo) return;
      logClick("favorite_feedback", { had_spot: hadSpot ? 1 : 0 });
      api.answerMyStationFeedback(pending.id, hadSpot).catch(() => {});
    });
  }, [pending, openConfirm]);

  const pick = async (c: ComplexCandidate) => {
    if (saving) return;
    const ok = await openConfirm({
      title: `${c.name}을 내 충전소에 넣을까요?`,
      description:
        "빈자리를 보여 드리고 충전이 끝나면 알려 드리기 위해 이 단지를 저장해요. 언제든 뺄 수 있어요.",
      confirmButton: "넣기",
      cancelButton: "취소",
    });
    if (!ok) return;
    logClick("favorite_add_complex", { stations: c.station_count });
    setSaving(c.address);
    try {
      setData(await api.addMyStation("complex", c.address, true));
      setQuery("");
      openToast("내 충전소에 넣었어요");
    } catch (e) {
      openToast(e instanceof Error ? e.message : "잠시 후 다시 시도해 주세요");
    } finally {
      setSaving(null);
    }
  };

  const remove = async (f: Favorite) => {
    const ok = await openConfirm({
      title: "내 충전소에서 뺄까요?",
      description: `${f.name}과 알림 신청이 함께 지워져요.`,
      confirmButton: "빼기",
      cancelButton: "취소",
    });
    if (!ok) return;
    logClick("favorite_remove", { kind: f.kind });
    try {
      await api.removeMyStation(f.id);
      setData((d) => d && { ...d, favorites: d.favorites.filter((x) => x.id !== f.id) });
      openToast("내 충전소에서 뺐어요");
    } catch (e) {
      openToast(e instanceof Error ? e.message : "잠시 후 다시 시도해 주세요");
    }
  };

  const setNotify = (id: number, notify: Favorite["notify"]) =>
    setData((d) => d && { ...d, favorites: d.favorites.map((f) => (f.id === id ? { ...f, notify } : f)) });

  const list = data?.favorites ?? [];
  const full = !!data && list.length >= data.max;

  return (
    <main className="page">
      <div className="nearby-intro">
        <h1 className="sr-only">내 충전소</h1>
        <ModeTabs
          current="favorites"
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
        ) : data === undefined ? (
          <Skeleton pattern="listOnly" repeatLastItemCount={2} />
        ) : list.length === 0 ? (
          <section className="fav-empty">
            <p className="fav-empty__title">아직 담은 충전소가 없어요</p>
            <p className="fav-empty__desc">주변에서 충전소를 고르고 별을 눌러 보세요</p>
            <Button size="large" variant="weak" display="block" onClick={() => navigate("/")}>
              주변 충전소 보기
            </Button>
          </section>
        ) : (
          <div className="fav-list">
            {list.map((f) => (
              <FavoriteCard
                key={f.id}
                fav={f}
                onNotifyChange={(n) => setNotify(f.id, n)}
                onOpenMap={() => {
                  logClick("favorite_open_map", { kind: f.kind });
                  navigate("/", { state: focusState(f) });
                }}
                onRemove={() => void remove(f)}
              />
            ))}
          </div>
        )}

        {data !== undefined && (
          <section className="home-search" aria-labelledby="home-search-title">
            <h2 className="home-search__title" id="home-search-title">
              아파트 충전기 추가
            </h2>
            {full ? (
              <p className="home-search__desc">내 충전소는 {data.max}곳까지 둘 수 있어요</p>
            ) : (
              <>
                <p className="home-search__desc">
                  아파트 충전기는 지도에 나오지 않아요. 이름이나 주소로 찾아서 담아 주세요.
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
                  담은 단지는 알림을 보내기 위해 저장돼요. 언제든 뺄 수 있어요.
                </p>
              </>
            )}
          </section>
        )}
      </div>
    </main>
  );
}
