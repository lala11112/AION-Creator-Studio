import { useState } from "react";
import { api } from "./api";
import { countText, openExternal, referenceText, type ReferenceCard, type ReferenceKind } from "./connectionRules";
import type { VideoItem, YouTube, YouTubeAnalytics, YouTubePopular, YouTubeSearch } from "./types";

export default function YouTubeReferencePanel({
  youtube,
  attachedUrls,
  onAttach,
  onConnect,
  onNotice,
}: {
  youtube: YouTube;
  attachedUrls: string[];
  onAttach: (card: ReferenceCard) => void;
  onConnect: () => void;
  onNotice: (message: string) => void;
}) {
  const [tab, setTab] = useState<ReferenceKind>("mine"),
    [analytics, setAnalytics] = useState<YouTubeAnalytics | null>(null),
    [query, setQuery] = useState(""),
    [results, setResults] = useState<VideoItem[]>([]),
    [searchMeta, setSearchMeta] = useState<{ cached: boolean; fetchedAt: string } | null>(null),
    [popular, setPopular] = useState<VideoItem[]>([]),
    [loading, setLoading] = useState(false),
    [error, setError] = useState("");
  const connected = youtube.connected;
  const needsAnalytics = connected && youtube.analytics === false;

  async function run(action: () => Promise<void>) {
    setLoading(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }
  function attach(video: VideoItem, kind: ReferenceKind) {
    onAttach({ url: video.url, title: video.title, kind, text: referenceText(video, kind) });
  }
  function VideoRow({ video, kind }: { video: VideoItem; kind: ReferenceKind }) {
    const attached = attachedUrls.includes(video.url);
    return (
      <li className="reference-row">
        {video.thumbnail && <img alt="" src={video.thumbnail} loading="lazy" />}
        <div>
          <strong>{video.title}</strong>
          <small>
            {video.channelTitle || "-"} · 조회수 {countText(video.views)}
            {typeof video.averageViewPercent === "number" ? ` · 평균 시청 ${video.averageViewPercent.toFixed(1)}%` : ""}
            {video.publishedAt ? ` · ${video.publishedAt.slice(0, 10)}` : ""}
          </small>
          <div className="button-row">
            <button disabled={attached} onClick={() => attach(video, kind)}>
              {attached ? "기획 채팅에 넣음" : "기획 채팅에 넣기"}
            </button>
            <button onClick={() => void openExternal(video.url).catch((e) => onNotice((e as Error).message))}>
              영상 보기 ↗
            </button>
          </div>
        </div>
      </li>
    );
  }
  return (
    <section className="panel youtube-reference" aria-label="유튜브 참고">
      <div className="panel-heading">
        <h2>유튜브 참고</h2>
        <span className="tag">내 채널 · 검색 · 인기</span>
      </div>
      {!connected ? (
        <div className="notice error" role="status">
          <span>YouTube를 연결하면 내 채널 성과와 검색·인기 영상을 기획에 참고할 수 있어요.</span>
          <button onClick={onConnect}>YouTube 연결하러 가기 →</button>
        </div>
      ) : needsAnalytics ? (
        <div className="notice error" role="status">
          <span>내 채널 성과를 보려면 분석 권한이 필요해요. 다시 연결하면 Google 동의 화면에서 추가합니다.</span>
          <button onClick={onConnect}>분석 권한 추가 · 다시 연결</button>
        </div>
      ) : null}
      <div className="conversation-tools reference-tabs" role="tablist">
        {(
          [
            ["mine", "내 채널 28일"],
            ["search", "검색"],
            ["popular", "인기 (KR)"],
          ] as [ReferenceKind, string][]
        ).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "selected" : ""} onClick={() => setTab(id)}>
            {label}
          </button>
        ))}
      </div>
      {error && (
        <div className="notice error" role="alert">
          <span>{error}</span>
          <button onClick={() => setError("")}>닫기</button>
        </div>
      )}
      {tab === "mine" && (
        <div className="reference-body">
          <button
            disabled={!connected || needsAnalytics || loading}
            onClick={() =>
              run(async () => setAnalytics(await api<YouTubeAnalytics>("/api/youtube/analytics")))
            }
          >
            {loading ? "불러오는 중…" : analytics ? "다시 불러오기" : "최근 28일 성과 불러오기"}
          </button>
          {analytics && (
            <>
              <dl className="reference-totals">
                <div><dt>조회수</dt><dd>{countText(analytics.totals.views)}</dd></div>
                <div><dt>시청 시간(분)</dt><dd>{countText(Math.round(analytics.totals.minutesWatched))}</dd></div>
                <div><dt>평균 시청(초)</dt><dd>{analytics.totals.averageViewSeconds.toFixed(1)}</dd></div>
                <div><dt>구독 순증</dt><dd>{analytics.totals.subscribersNet >= 0 ? "+" : ""}{analytics.totals.subscribersNet}</dd></div>
              </dl>
              <small className="hint">
                {analytics.window.startDate} ~ {analytics.window.endDate} · 분석 데이터는 하루 정도 늦게 반영돼요.
              </small>
              <ul className="reference-list">
                {analytics.videos.map((video) => (
                  <VideoRow key={video.id} video={video} kind="mine" />
                ))}
              </ul>
              {!analytics.videos.length && <p className="hint">이 기간에 조회된 내 영상이 없어요.</p>}
            </>
          )}
        </div>
      )}
      {tab === "search" && (
        <div className="reference-body">
          <form
            className="reference-search"
            onSubmit={(e) => {
              e.preventDefault();
              if (query.trim().length >= 2)
                void run(async () => {
                  const found = await api<YouTubeSearch>("/api/youtube/search", "POST", { query });
                  setResults(found.items);
                  setSearchMeta({ cached: found.cached, fetchedAt: found.fetchedAt });
                });
            }}
          >
            <input
              aria-label="유튜브 검색어"
              value={query}
              maxLength={100}
              disabled={!connected || needsAnalytics}
              placeholder="검색어 (한국어 영상 위주)"
              onChange={(e) => setQuery(e.target.value)}
            />
            <button type="submit" disabled={!connected || loading || query.trim().length < 2}>
              검색
            </button>
          </form>
          <small className="hint">
            검색 1회는 YouTube 할당량 100을 씁니다(하루 10,000). 결과는 24시간 보관해 같은 검색은 다시 쓰지 않아요.
            {searchMeta ? ` ${searchMeta.cached ? "저장된 결과" : "새 결과"} · ${new Date(searchMeta.fetchedAt).toLocaleString("ko-KR")}` : ""}
          </small>
          <ul className="reference-list">
            {results.map((video) => (
              <VideoRow key={video.id} video={video} kind="search" />
            ))}
          </ul>
        </div>
      )}
      {tab === "popular" && (
        <div className="reference-body">
          <button
            disabled={!connected || needsAnalytics || loading}
            onClick={() =>
              run(async () => setPopular((await api<YouTubePopular>("/api/youtube/popular")).items))
            }
          >
            {popular.length ? "인기 영상 다시 보기" : "지금 인기 영상 보기 (KR)"}
          </button>
          <small className="hint">인기 목록은 할당량 1을 씁니다. 24시간 보관해요.</small>
          <ul className="reference-list">
            {popular.map((video) => (
              <VideoRow key={video.id} video={video} kind="popular" />
            ))}
          </ul>
        </div>
      )}
      <small className="hint">
        첨부한 참고는 다음 기획 메시지에 함께 보내고 나면 비워집니다. 최대 3개, 항목당 1,500자.
      </small>
    </section>
  );
}
