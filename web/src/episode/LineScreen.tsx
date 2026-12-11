import { useEffect, useState } from "react";
import { api, mediaUrl } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import type { CameraPreset, EpisodeProject } from "./episodeTypes";
import { RELEASE, UNCERTAIN, usdText } from "./gameKitRules";
import JobProgress from "./JobProgress";
import { acceptedClip, speakerLabel, type ScriptLine } from "./lineRules";
import {
  BUILT_NOTE, CAMERA_NAMES, DEV_WORDS, SCREEN_LIMIT, cutAt, cutPlace, editable, hasCamera, offersSketch, pictureModel, screenProblem, sketchState,
} from "./screenRules";
import { sourceLabel } from "./ScriptStep";
import { useEpisodeJob } from "./useEpisodeJob";
import { payArmed } from "./voiceRules";
import "./prep.css";

/** The screen that goes with one line: the picture the video will show while it is spoken (the scene's clip once it
 *  is filmed, a picture drawn of the cut, or the cut's words on an empty frame) with the line under it as its caption,
 *  and the cut's words to change right there. A picture is one paid request, made only on a press. */
export default function LineScreen({ context, project, lines, line, me, locked = false }: {
  context: EpisodeContext; project: EpisodeProject; lines: ScriptLine[]; line: ScriptLine; me: string; locked?: boolean;
}) {
  const job = useEpisodeJob(context);
  const scene = project.scenes[line.sceneIndex];
  const at = cutAt(scene, lines, line);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [camera, setCamera] = useState<CameraPreset | null>(null);
  const [problem, setProblem] = useState("");
  const [saving, setSaving] = useState(false);
  const [asked, setAsked] = useState<number | null>(null);
  const [noPicture, setNoPicture] = useState(false);
  const cutId = at?.cut.id;
  // Another line may sit on another cut: what was typed or asked belongs to the cut it was for.
  useEffect(() => {
    setEditing(false);
    setProblem("");
    setAsked(null);
    setNoPicture(false);
  }, [cutId]);
  if (!at) return null;

  const { cut } = at;
  const sketch = project.sketches?.[cut.id];
  const drawn = sketchState(sketch, cut);
  const clip = cut.source !== "dev" && hasCamera(cut) ? acceptedClip(project, line.sceneId) : null;
  const picture = sketch?.file && !noPicture
    ? `/api/projects/${encodeURIComponent(project.id)}/cut-sketch/${encodeURIComponent(cut.id)}?v=${encodeURIComponent(sketch.at ?? "")}` : "";
  const cameraName = hasCamera(cut) ? CAMERA_NAMES.find((c) => c.id === cut.camera)?.label : "";
  const tag = [cutPlace(at.index, at.count), sourceLabel(cut.source), cameraName].filter(Boolean).join(" · ");
  const drawing = job.busy === "cut-sketch";
  // The price is the chosen picture model's (settings › 그림 모델); the engine asks for the same amount.
  const drawer = pictureModel(context.settings);
  const usd = drawer?.usd ?? 0;
  const canDraw = editable(cut) && offersSketch(context.currentSeries) && !clip && !!drawer;

  function open() {
    setDraft(cut.content);
    setCamera(cut.camera);
    setProblem("");
    setEditing(true);
  }
  async function save() {
    const wrong = screenProblem(draft);
    if (wrong) return setProblem(wrong);
    const content = draft.replace(/\s+/g, " ").trim();
    if (content === cut.content && camera === cut.camera) return setEditing(false);
    setSaving(true);
    try {
      const body = { cutId: cut.id, content, ...(hasCamera(cut) ? { camera } : {}) };
      context.setProject(await api<EpisodeProject>(`/api/projects/${encodeURIComponent(project.id)}/cut-edit`, "POST", body));
      setEditing(false);
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  function draw(usd: number) {
    setAsked(null);
    setNoPicture(false);
    void job.start("cut-sketch", { cutId: cut.id, confirmUsd: usd });
  }
  async function release() {
    const updated = await job.act("cut-sketch-release", { cutId: cut.id });
    if (updated) context.setProject(updated);
  }

  return (
    <div className="ep-screen" aria-label="이 대사 때 화면">
      <div className={`ep-screen-frame${clip || picture ? "" : " words"}`}>
        <span className={`ep-screen-tag${picture && !clip && drawn === "stale" ? " stale" : ""}`}>
          {clip ? `${tag} · 찍은 영상` : picture ? (drawn === "stale" ? "고치기 전 그림" : `${tag} · AI 그림`) : tag}
        </span>
        {clip ? <video key={clip} src={mediaUrl(project.id, clip)} autoPlay muted loop playsInline />
          : picture ? <img src={picture} alt={`화면 그림: ${sketch?.content ?? cut.content}`} onError={() => setNoPicture(true)} />
          : <p>{editable(cut) ? cut.content : DEV_WORDS}</p>}
        <span className="ep-screen-caption"><b>{speakerLabel(line.speaker, me)}</b> {line.text}</span>
      </div>

      {editable(cut) && (editing ? (
        <div className="ep-screen-edit">
          <textarea aria-label="화면에 보일 것" autoFocus value={draft} maxLength={SCREEN_LIMIT} placeholder="이 대사 때 화면에 무엇이 보이는지 써요"
            onChange={(e) => { setDraft(e.target.value); setProblem(""); }}
            onKeyDown={(e) => {
              e.stopPropagation();        // the lines view moves on with Enter and the arrows
              if (e.key === "Escape") setEditing(false);
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void save();
            }} />
          {hasCamera(cut) && (
            <div className="ep-screen-cams" role="group" aria-label="카메라">
              {CAMERA_NAMES.map((c) => (
                <button key={c.id} type="button" className={`ep-chip${camera === c.id ? " on" : ""}`} aria-pressed={camera === c.id}
                  onClick={() => setCamera(c.id)}>{c.label}</button>
              ))}
            </div>
          )}
          {problem && <div className="ep-error" role="alert">{problem}</div>}
          {at.count > 1 && <small>이 화면은 장면 안의 다른 대사와 같이 써요. 바꾸면 그 대사들의 화면도 바뀌어요.</small>}
          {acceptedClip(project, line.sceneId) && <small className="ep-warn">{BUILT_NOTE}</small>}
          <div className="ep-row">
            <button className="ep-btn" type="button" disabled={saving} onClick={() => void save()}>화면 저장</button>
            <button className="ep-link" type="button" onClick={() => setEditing(false)}>취소</button>
          </div>
        </div>
      ) : (
        <button className="ep-screen-say" type="button" disabled={locked || drawing} title="눌러서 화면 고치기" onClick={open}>
          <b>🖥 화면</b><span>{cut.content}</span><span className="ep-line-pen" aria-hidden>✎</span>
        </button>
      ))}

      {drawing && job.view && <JobProgress job={job.view} />}
      {job.error && <div className="ep-error" role="alert">{job.error}</div>}
      {drawn === "unsure" && !drawing && (
        <div className="ep-row">
          <small className="ep-warn">{UNCERTAIN}</small>
          <button className="ep-btn ghost" type="button" onClick={() => void release()}>{RELEASE}</button>
        </div>
      )}
      {canDraw && !editing && !drawing && drawn !== "unsure" && (asked !== null ? (
        <div className="ep-row">
          <span className="ep-kit-quote">fal.ai에 <b>{usdText(usd)}</b>를 내고 이 화면을 그림 한 장으로 그려요. 그릴까요? <small>그림 모델: {drawer?.name}</small></span>
          <button className="ep-btn" type="button" onClick={() => payArmed(asked, Date.now()) && draw(usd)}>{usdText(usd)} 결제하고 그리기</button>
          <button className="ep-link" type="button" onClick={() => setAsked(null)}>취소</button>
        </div>
      ) : drawn === "fetch" ? (
        <div className="ep-row">
          <button className="ep-btn ghost" type="button" onClick={() => draw(0)}>그림 받아 오기</button>
          <small>이미 보낸 요청의 결과를 받아 와요. 돈이 더 들지 않아요.</small>
        </div>
      ) : (
        <div className="ep-row">
          <button className="ep-btn ghost" type="button" disabled={locked} onClick={() => setAsked(Date.now())}>
            {drawn === "none" ? "그림으로 미리 보기" : drawn === "stale" ? "고친 화면으로 다시 그리기" : "다시 그리기"} · {usdText(usd)}
          </button>
          {drawn === "none" && <small>AI가 이 화면을 그림 한 장으로 그려 줘요. 계획을 보는 용도라 영상에는 안 들어가요.</small>}
        </div>
      ))}
    </div>
  );
}
