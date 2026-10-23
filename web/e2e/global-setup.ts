import { spawn, spawnSync } from "node:child_process";
import {
  mkdirSync,
  writeFileSync,
  existsSync,
  readFileSync,
  openSync,
} from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

export default async function setup() {
  const app = resolve(fileURLToPath(new URL("../..", import.meta.url)));
  const run = resolve(app, ".runtime", `browser-qa-${Date.now()}`),
    data = resolve(run, "data");
  mkdirSync(data, { recursive: true });
  writeFileSync(
    resolve(data, "settings.json"),
    JSON.stringify({ provider: "api" }),
  );
  writeFileSync(resolve(run, "media-config.json"), "{}");
  const ffmpeg = process.env.STUDIO_E2E_FFMPEG || "C:\\ffmpeg\\bin\\ffmpeg.exe";
  const mkv = resolve(run, "synthetic-lossless.mkv"),
    video = resolve(run, "synthetic-multitrack.mp4"),
    voice = resolve(run, "synthetic-voice-tone.wav"),
    bgm = resolve(run, "synthetic-bgm-tone.wav");
  const generate = (args: string[]) => {
    const r = spawnSync(ffmpeg, ["-v", "error", "-n", ...args], {
      windowsHide: true,
      encoding: "utf8",
    });
    if (r.status !== 0)
      throw Error(
        r.stderr || r.error?.message || "FFmpeg fixture generation failed",
      );
  };
  generate([
    "-f",
    "lavfi",
    "-i",
    "testsrc2=size=640x360:rate=30:duration=3",
    "-f",
    "lavfi",
    "-i",
    "sine=frequency=220:sample_rate=48000:duration=3",
    "-f",
    "lavfi",
    "-i",
    "sine=frequency=660:sample_rate=48000:duration=3",
    "-map",
    "0:v",
    "-map",
    "1:a",
    "-map",
    "2:a",
    "-c:v",
    "libx264",
    "-pix_fmt",
    "yuv420p",
    "-c:a",
    "aac",
    video,
  ]);
  generate([
    "-f",
    "lavfi",
    "-i",
    "testsrc2=size=320x180:rate=30:duration=0.8",
    "-f",
    "lavfi",
    "-i",
    "sine=frequency=330:sample_rate=48000:duration=0.8",
    "-c:v",
    "ffv1",
    "-c:a",
    "pcm_s16le",
    mkv,
  ]);
  for (const [file, freq, duration] of [
    [voice, "440", "0.8"],
    [bgm, "110", "3"],
  ])
    generate([
      "-f",
      "lavfi",
      "-i",
      `sine=frequency=${freq}:sample_rate=48000:duration=${duration}`,
      file,
    ]);
  const knownImage = resolve(
    app,
    ".runtime/ai-smoke/edited/76effdbdd53646a0876c7cbc383718cf.png",
  );
  const image =
    process.env.STUDIO_E2E_IMAGE ||
    (existsSync(knownImage)
      ? knownImage
      : resolve(run, "synthetic-reference.bmp"));
  const imageIsAi = resolve(image) === knownImage && existsSync(knownImage);
  if (process.env.STUDIO_E2E_IMAGE && !existsSync(image))
    throw Error(
      "STUDIO_E2E_IMAGE does not exist; choose an actual local image.",
    );
  if (!existsSync(image))
    generate([
      "-f",
      "lavfi",
      "-i",
      "color=c=0x879b78:s=640x360",
      "-frames:v",
      "1",
      image,
    ]);
  const session = resolve(run, "session.json"),
    log = openSync(resolve(run, "server.log"), "a");
  const child = spawn(
    process.env.STUDIO_E2E_PYTHON || "python",
    [
      resolve(app, "launch.py"),
      "--no-browser",
      "--port",
      "0",
      "--data-dir",
      data,
      "--media-config",
      resolve(run, "media-config.json"),
      "--session-file",
      session,
    ],
    { cwd: app, windowsHide: true, stdio: ["ignore", log, log] },
  );
  try {
    for (let i = 0; i < 300 && !existsSync(session); i++) {
      if (child.exitCode !== null)
        throw Error(
          `Owned server exited ${child.exitCode}: ${readFileSync(resolve(run, "server.log"), "utf8")}`,
        );
      await new Promise((r) => setTimeout(r, 100));
    }
    if (!existsSync(session)) throw Error("Owned server did not start");
    const state = {
      ...JSON.parse(readFileSync(session, "utf8")),
      run,
      mkv,
      video,
      voice,
      bgm,
      image,
      imageIsAi,
      imageSupplied: !!process.env.STUDIO_E2E_IMAGE,
      syntheticMedia: true,
      voiceIsTone: true,
      liveAiCalled: false,
      oauthCalled: false,
      uploadCalled: false,
    };
    writeFileSync(
      resolve(run, "evidence.json"),
      JSON.stringify(state, null, 2),
    );
    process.env.STUDIO_E2E_RUN = run;
    process.env.STUDIO_E2E_STATE = JSON.stringify(state);
    writeFileSync(
      resolve(app, ".runtime/browser-qa-latest.json"),
      JSON.stringify({ run, pid: child.pid, port: state.port }, null, 2),
    );
    return async () => {
      if (child.exitCode === null) child.kill();
    };
  } catch (e) {
    if (child.exitCode === null) child.kill();
    throw e;
  }
}
