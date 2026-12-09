import { useEffect, useState } from "react";
import { api, exportUrl } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import type { EpisodeExport } from "./episodeTypes";
import { bgmOptions, descriptionText, fileSize, finishStale, finishSwitches, SOURCE_LABEL, type PublishState } from "./publishRules";
import type { useEpisodeJob } from "./useEpisodeJob";

/** A button that copies one text and says so for a moment. Where the clipboard is refused, the text is shown selected. */
function Copy({ text, label = "복사" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setDone(true);
      window.setTimeout(() => setDone(false), 1500);
    } catch {
      window.prompt("아래 글을 복사해 주세요", text);
    }
  }
  return <button className="ep-btn ghost ep-copy-btn" disabled={!text} onClick={copy}>{done ? "✓ 복사했어요" : `📋 ${label}`}</button>;
}

/** What uploading to YouTube needs besides the video: the thumbnail, title ideas and a description to copy, and the
 *  three things the creator may change before making the video again (the opening words, the thumbnail words, the
 *  music). Nothing here uploads anything. */
export default function PublishCard({ context, job, latest, onMakeAgain }: {
  context: EpisodeContext; job: ReturnType<typeof useEpisodeJob>; latest?: EpisodeExport; onMakeAgain: () => void;
}) {
  const project = context.project!;
  const [state, setState] = useState<PublishState | null>(null);
  const [hook, setHook] = useState("");
  const [thumbnail, setThumbnail] = useState("");
  const [bgm, setBgm] = useState("auto");
  useEffect(() => {
    let alive = true;
    api<PublishState>(`/api/projects/${encodeURIComponent(project.id)}/publish`)
      .then((s) => {
        if (!alive) return;
        setState(s);
        setHook(s.words.hook);
        setThumbnail(s.words.thumbnail);
        setBgm(s.words.bgm);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [project.id, project.revision]);
  if (!state) return null;

  const on = finishSwitches(context.settings);
  const { words, limits } = state;
  const changes = {
    ...(hook.trim() !== words.hook ? { hook: hook.trim() } : {}),
    ...(thumbnail.trim() !== words.thumbnail ? { thumbnail: thumbnail.trim() } : {}),
    ...(bgm !== words.bgm ? { bgm } : {}),
  };
  const dirty = Object.keys(changes).length > 0;
  const stale = finishStale(state.changedAt, latest?.createdAt);
  const asking = job.busy === "episode-publish";
  return (
    <div className="ep-publish">
      {latest?.thumbnail && (
        <div className="ep-publish-thumb">
          <img src={exportUrl(project.id, latest.id, false, "thumbnail")} alt="썸네일" />
          <a className="ep-btn ghost" href={exportUrl(project.id, latest.id, true, "thumbnail")}>⬇ 썸네일 저장</a>
        </div>
      )}
      {on.on ? (
        <div className="ep-publish-words">
          <label className="ep-field">
            <span>첫 화면 글자 <small>{SOURCE_LABEL[words.source]} · {limits.hook}자까지</small></span>
            <input value={hook} maxLength={limits.hook} onChange={(e) => setHook(e.target.value)} placeholder="비워 두면 AI나 주제의 글자로 돌아가요" />
          </label>
          <label className="ep-field">
            <span>썸네일 글자 <small>{limits.thumbnail}자까지</small></span>
            <input value={thumbnail} maxLength={limits.thumbnail} onChange={(e) => setThumbnail(e.target.value)} />
          </label>
          {on.bgm && state.bgm.tracks.length > 0 && (
            <label className="ep-field">
              배경 음악
              <select value={bgm} onChange={(e) => setBgm(e.target.value)}>
                {bgmOptions(state.bgm).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            </label>
          )}
          <div className="ep-row">
            <button className="ep-btn" disabled={!dirty || !!job.busy} onClick={() => job.act("publish-apply", changes)}>바꾸기</button>
            {!dirty && stale && (
              <>
                <span className="ep-muted">바꾼 내용은 다시 만들면 들어가요.</span>
                <button className="ep-link" disabled={!!job.busy} onClick={onMakeAgain}>↻ 다시 만들기</button>
              </>
            )}
          </div>
        </div>
      ) : (
        <p className="ep-muted ep-publish-words">
          영상 다듬기가 꺼져 있어서 첫 화면 글자와 썸네일은 만들지 않아요.{" "}
          <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button>
        </p>
      )}
      <div className="ep-publish-copy">
        <strong>제목 <small className="ep-muted">마음에 드는 걸 복사해서 유튜브에 붙여 넣어요</small></strong>
        {words.titles.map((title, i) => (
          <div key={i} className="ep-publish-line">
            <span>{title}</span>
            <Copy text={title} />
          </div>
        ))}
        <strong>설명과 태그{latest?.chapters?.length ? <small className="ep-muted"> 유튜브 챕터도 같이 들어 있어요</small> : null}</strong>
        <div className="ep-publish-line">
          <span className="ep-publish-desc">{descriptionText(words, latest?.chapters)}</span>
          <Copy text={descriptionText(words, latest?.chapters)} />
        </div>
        <div className="ep-links">
          <button className="ep-link" disabled={!!job.busy} onClick={() => job.start("episode-publish")}>
            {asking ? "AI가 쓰는 중…" : "✨ AI에게 새로 추천받기"}
          </button>
          {latest?.shorts && <span className="ep-muted">쇼츠 {fileSize(latest.shorts.size)} · 썸네일 1280×720</span>}
        </div>
      </div>
    </div>
  );
}
