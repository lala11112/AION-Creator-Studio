import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";
import { writeFileSync } from "node:fs";

const state = () => JSON.parse(process.env.STUDIO_E2E_STATE!);
async function request(
  page: Page,
  path: string,
  method = "GET",
  body?: unknown,
) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const r = await fetch(path, {
        method,
        headers: body ? { "Content-Type": "application/json" } : undefined,
        body: body ? JSON.stringify(body) : undefined,
      });
      return { status: r.status, data: await r.json() };
    },
    { path, method, body },
  );
}
async function currentProject(page: Page, title: string) {
  const b = await request(page, "/api/bootstrap");
  const summary = b.data.projects.find((p: any) => p.title === title);
  expect(summary).toBeTruthy();
  return (await request(page, `/api/projects/${summary.id}`)).data;
}
async function openNew(
  page: Page,
  mode: "script" | "highlight",
  title: string,
) {
  await page.goto(state().url);
  await page
    .locator(".mode-grid")
    .getByRole("button", {
      name: mode === "script" ? /대본·내레이션/ : /방송 하이라이트/,
    })
    .click();
  await page.getByLabel("프로젝트 이름").fill(title);
  await page.getByRole("button", { name: "작업실 열기 ↗" }).click();
  await expect(page.getByLabel("프로젝트 제목")).toHaveValue(title);
}
async function save(page: Page) {
  const button = page.getByRole("button", { name: "저장", exact: true });
  if (await button.isEnabled()) await button.click();
  await expect(
    page.getByText("모든 변경 저장됨", { exact: true }),
  ).toBeVisible();
}
async function attach(page: Page, title: string, file: string) {
  const field = page
    .locator(".media-field")
    .filter({ has: page.getByText(title, { exact: true }) });
  await field.locator("input[type=file]").setInputFiles(file);
  await expect(page.locator(".banner.notice")).toContainText(
    file.split(/[\\/]/).at(-1)!,
  );
}
async function screenshot(page: Page, name: string) {
  await page.screenshot({ path: resolve(state().run, name), fullPage: true });
}
test("script route saves full Korean text, imports real assets, captions/style and renders actual MP4", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(state().url);
  await screenshot(page, "home-desktop.png");
  const title = "브라우저 검증 · 대본 작업",
    script =
      "해작: 오늘은 장면을 직접 만들어 봅니다.\n시청자: 화자와 전체 대사를 그대로 보존해 주세요.\n\n해작: 줄바꿈도, 마지막 문장도 남겨 둡니다.";
  await openNew(page, "script", title);
  await expect(page.getByText("장면부터 시작해요.")).toBeVisible();
  await page.getByRole("button", { name: "장면 추가", exact: true }).click();
  await page.getByLabel("장면 제목").fill("직접 만든 첫 장면");
  await page.getByLabel("화자", { exact: true }).fill("해작 / 시청자");
  await page.getByLabel("대본 전체").fill(script);
  await page
    .getByLabel("화면·촬영 설명")
    .fill("합성 테스트 패턴 위에 실제 편집 자막을 확인한다. 실제 촬영이 아님.");
  await save(page);
  await page.reload();
  await page.getByRole("button", { name: new RegExp(title) }).click();
  await expect(page.getByLabel("대본 전체")).toHaveValue(script);
  await expect(page.getByLabel("화자", { exact: true })).toHaveValue(
    "해작 / 시청자",
  );
  await page.getByRole("tab", { name: "파일·길이" }).click();
  await attach(page, "촬영 영상", state().video);
  await attach(page, "내레이션", state().voice);
  await attach(page, "콘티·이미지", state().image);
  await expect(page.getByLabel("원본 소리 트랙")).toBeVisible();
  await page.getByLabel("원본 소리 트랙").selectOption("1");
  await page.getByLabel("원본 시작 (초)").fill("0.3");
  await page.getByLabel("원본 끝 (초)").fill("1.3");
  await expect(page.getByLabel("장면 길이 (초)")).toHaveValue("1");
  await page.getByRole("tab", { name: "자막", exact: true }).click();
  await page.getByRole("button", { name: "자막 추가", exact: true }).click();
  await page.getByLabel("자막 1 내용").fill("합성 입력 · 실제 녹화 아님");
  await page
    .locator(".caption-timing")
    .getByLabel("끝", { exact: true })
    .fill("0.9");
  await expect(page.locator(".caption-overlay")).toContainText(
    "합성 입력 · 실제 녹화 아님",
  );
  await page.locator(".style-details summary").click();
  await attach(page, "배경 음악", state().bgm);
  await page
    .getByLabel("컷·편집 리듬")
    .fill("반응이 변할 때 컷, 긴 설명은 줄인다.");
  await page
    .getByLabel("화면 구도·촬영 스타일")
    .fill("손과 도구는 근접 화면으로.");
  await page
    .getByLabel("자막 말투·사용 원칙")
    .fill("원문 보존, 중요한 순간만 강조.");
  await page
    .getByLabel("참고 예시·기억할 스타일")
    .fill("따뜻한 책상 장면과 검은 잉크의 대비.");
  await page
    .locator(".style-notes input[type=file]")
    .setInputFiles(state().image);
  await expect(page.locator(".style-references img")).toHaveCount(1);
  await page.getByLabel("스타일 이름").fill("검증용 스타일");
  await page
    .getByRole("button", { name: "이 스타일 저장", exact: true })
    .click();
  await expect(page.locator(".banner.notice")).toContainText(
    "스타일을 저장했습니다.",
  );
  await page.getByLabel("컷·편집 리듬").fill("임시 변경");
  await page
    .getByLabel("저장한 스타일")
    .selectOption({ label: "검증용 스타일" });
  await expect(page.getByLabel("컷·편집 리듬")).toHaveValue(
    "반응이 변할 때 컷, 긴 설명은 줄인다.",
  );
  await save(page);
  const saved = await currentProject(page, title);
  expect(saved.scenes[0].script).toBe(script);
  expect(saved.scenes[0].audioStream).toBe(1);
  expect(saved.style.referenceImages).toHaveLength(1);
  expect(saved.bgmAssetId).toBeTruthy();
  await page.locator(".style-details summary").click();
  await page.getByRole("tab", { name: "대본·촬영" }).click();
  await screenshot(page, "script-desktop.png");
  await page.getByRole("button", { name: "장면 추가", exact: true }).click();
  await page
    .getByLabel("장면 제목")
    .fill(
      state().imageIsAi
        ? "이전에 생성한 실제 AI 이미지"
        : state().imageSupplied
          ? "직접 가져온 참고 이미지"
          : "합성 테스트 이미지",
    );
  await page
    .getByLabel("대본 전체")
    .fill(
      state().imageIsAi
        ? "해작: 이 이미지는 이전 실제 AI 생성 결과를 가져온 것입니다."
        : "해작: 이 이미지는 회귀 검증용으로 가져온 파일입니다. 브라우저에서 AI를 호출하지 않았습니다.",
    );
  await page.getByRole("tab", { name: "파일·길이" }).click();
  const imageField = page
    .locator(".media-field")
    .filter({ has: page.getByText("콘티·이미지", { exact: true }) });
  await imageField.locator("select").selectOption(saved.scenes[0].imageAssetId);
  await page.getByLabel("장면 길이 (초)").fill("0.8");
  await save(page);
  await screenshot(page, "image-scene-desktop.png");
  await page.getByRole("button", { name: "영상 만들기", exact: true }).click();
  await page
    .getByRole("button", { name: "새 MP4 만들기", exact: true })
    .click();
  await expect(page.locator("dialog .job-card.succeeded")).toBeVisible({
    timeout: 60000,
  });
  const rendered = await currentProject(page, title);
  expect(rendered.exports).toHaveLength(1);
  expect(rendered.exports[0].validation.fullDecode).toBe("passed");
  await expect(page.locator("dialog .export-player")).toHaveJSProperty(
    "readyState",
    4,
    { timeout: 15000 },
  );
  const media = await page
    .locator("dialog .export-player")
    .evaluate((v: HTMLVideoElement) => ({
      duration: v.duration,
      width: v.videoWidth,
      height: v.videoHeight,
      src: v.currentSrc,
      error: v.error?.message,
    }));
  expect(media.duration).toBeCloseTo(1.8, 1);
  expect(media.width).toBeGreaterThan(0);
  expect(media.error).toBeUndefined();
  await page
    .locator("dialog .export-player")
    .evaluate((v: HTMLVideoElement) => {
      v.muted = true;
      return v.play();
    });
  await expect
    .poll(() =>
      page
        .locator("dialog .export-player")
        .evaluate((v: HTMLVideoElement) => v.currentTime),
    )
    .toBeGreaterThan(0.1);
  const bytes = await page.request.get(
    new URL(
      `/api/exports/${rendered.id}/${rendered.exports[0].id}?download=1`,
      state().url,
    ).href,
  );
  expect(bytes.status()).toBe(200);
  expect(bytes.headers()["content-type"]).toContain("video/mp4");
  expect((await bytes.body()).length).toBeGreaterThan(1000);
  writeFileSync(
    resolve(state().run, "render-browser-evidence.json"),
    JSON.stringify(
      {
        projectId: rendered.id,
        export: rendered.exports[0],
        media,
        downloadBytes: (await bytes.body()).length,
        syntheticInput: true,
        aiImageImported: state().imageIsAi,
        imageImported: true,
        liveAiViaBrowser: false,
      },
      null,
      2,
    ),
  );
  await screenshot(page, "export-desktop.png");
  await page.getByRole("button", { name: "닫기", exact: true }).click();
  await page
    .getByRole("button", { name: "진행 알림 닫기", exact: true })
    .click();
  await page.setViewportSize({ width: 390, height: 844 });
  await screenshot(page, "script-mobile.png");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await expect(page.getByLabel("장면 제목")).toBeVisible();
  expect(errors).toEqual([]);
});
test("highlight route previews mocked candidates, adjusts source trim and adopts a scene", async ({
  page,
}) => {
  const title = "브라우저 검증 · 모의 후보";
  await openNew(page, "highlight", title);
  await page
    .locator(".highlight-panel input[type=file]")
    .setInputFiles(state().video);
  await expect(page.locator(".banner.notice")).toContainText(
    "synthetic-multitrack.mp4",
  );
  let project = await currentProject(page, title);
  project.highlights = [
    {
      id: "mock-highlight",
      start: 0.4,
      end: 1.5,
      title: "모의 AI 후보 · 테스트 패턴",
      reason:
        "브라우저 회귀를 위한 모의 후보이며 실제 AI 분석 결과가 아닙니다.",
      sourceAssetId: project.assets[0].id,
      included: false,
    },
  ];
  const updated = await request(page, `/api/projects/${project.id}`, "PUT", {
    project,
    expectedRevision: project.revision,
  });
  expect(updated.status).toBe(200);
  await page.reload();
  await page.getByRole("button", { name: new RegExp(title) }).click();
  await page
    .getByRole("button", { name: /모의 AI 후보 · 테스트 패턴/ })
    .click();
  await expect(page.locator(".preview-frame video")).toHaveJSProperty(
    "readyState",
    4,
  );
  await page.getByLabel("모의 AI 후보 · 테스트 패턴 시작").fill("0.5");
  await page.getByLabel("모의 AI 후보 · 테스트 패턴 끝").fill("1.2");
  await page
    .getByRole("button", { name: "장면으로 가져오기", exact: true })
    .click();
  await expect(page.getByLabel("장면 제목")).toHaveValue(
    "모의 AI 후보 · 테스트 패턴",
  );
  await save(page);
  project = await currentProject(page, title);
  expect(project.scenes[0].duration).toBeCloseTo(0.7);
  expect(project.scenes[0].videoIn).toBe(0.5);
  expect(project.scenes[0].videoOut).toBe(1.2);
  expect(project.highlights[0].included).toBe(true);
  await screenshot(page, "highlight-desktop.png");
  await page.getByRole("button", { name: "장면 보관", exact: true }).click();
  await expect(page.locator(".scene-card")).toHaveCount(0);
  await page.getByLabel("보관한 장면 보기").check();
  await expect(page.locator(".scene-card.archived")).toHaveCount(1);
  await page.getByRole("button", { name: "장면 복원", exact: true }).click();
  await expect(page.locator(".scene-card.archived")).toHaveCount(0);
  await save(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await screenshot(page, "highlight-mobile.png");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
test("revision conflict keeps local script; settings and disconnected YouTube show truthful status", async ({
  page,
}) => {
  const title = "브라우저 검증 · 충돌";
  await openNew(page, "script", title);
  await page.getByRole("button", { name: "장면 추가", exact: true }).click();
  await page.getByLabel("대본 전체").fill("저장된 원문");
  await save(page);
  const remote = await currentProject(page, title);
  remote.title += " (외부 변경)";
  expect(
    (
      await request(page, `/api/projects/${remote.id}`, "PUT", {
        project: remote,
        expectedRevision: remote.revision,
      })
    ).status,
  ).toBe(200);
  await page
    .getByLabel("대본 전체")
    .fill("로컬에서 계속 쓴 원문 · 지우지 말 것");
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(
    "다른 작업에서 프로젝트가 변경되었습니다.",
  );
  await expect(page.getByLabel("대본 전체")).toHaveValue(
    "로컬에서 계속 쓴 원문 · 지우지 말 것",
  );
  await screenshot(page, "revision-conflict.png");
  await page
    .getByRole("button", { name: "최근 저장본 열기", exact: true })
    .click();
  await page.getByRole("button", { name: "설정", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText("API 연결");
  await expect(page.getByRole("dialog")).toContainText("현재 실행 중에만 보관");
  await expect(page.locator("dialog input[type=password]")).toHaveValue("");
  await page.getByRole("button", { name: "닫기", exact: true }).last().click();
  await page.getByRole("button", { name: "YouTube", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText(
    "YouTube 연결을 확인하세요.",
  );
  await expect(
    page.getByRole("button", { name: "Google에서 연결 승인" }),
  ).toBeDisabled();
  await screenshot(page, "youtube-disconnected.png");
  await page.getByRole("button", { name: "닫기", exact: true }).click();
});

test("unsupported MKV prepares and retries a real H264 browser proxy; a render job can be cancelled", async ({
  page,
}) => {
  const title = "브라우저 검증 · 미리보기 변환";
  await openNew(page, "script", title);
  await page.getByRole("button", { name: "장면 추가", exact: true }).click();
  await page.getByRole("tab", { name: "파일·길이" }).click();
  await page.route("**/media/**", (route) =>
    route.fulfill({
      status: 415,
      body: "Deliberate browser-regression failure; not an actual media service outage",
    }),
  );
  await attach(page, "촬영 영상", state().mkv);
  await expect
    .poll(
      async () => {
        const p = await currentProject(page, title);
        return p.assets[0].previewReady;
      },
      { timeout: 30000 },
    )
    .toBe(true);
  await expect(
    page.getByRole("button", { name: "미리보기 다시 만들기", exact: true }),
  ).toBeEnabled();
  await page.unroute("**/media/**");
  const retryResponse = page.waitForResponse(
    (r) => r.url().endsWith("/preview") && r.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: "미리보기 다시 만들기", exact: true })
    .click();
  const retry = await retryResponse;
  expect(retry.status()).toBe(202);
  const retryJob = (await retry.json()).job;
  await expect
    .poll(
      async () => {
        return (await request(page, `/api/jobs/${retryJob.id}`)).data.status;
      },
      { timeout: 30000 },
    )
    .toBe("succeeded");
  await expect(page.locator(".preview-frame video")).toHaveJSProperty(
    "readyState",
    4,
  );
  const p = await currentProject(page, title);
  expect(p.assets[0].previewNeeded).toBe(true);
  expect(p.assets[0].name).toBe("synthetic-lossless.mkv");
  await expect(page.locator(".preview-frame video")).toHaveAttribute(
    "src",
    /preview=ready/,
  );
  await save(page);
  await page.getByRole("button", { name: "영상 만들기", exact: true }).click();
  await page
    .getByRole("button", { name: "새 MP4 만들기", exact: true })
    .click();
  await page
    .locator("dialog .job-card")
    .getByRole("button", { name: "취소", exact: true })
    .click();
  await expect(page.locator("dialog .job-card.cancelled")).toBeVisible({
    timeout: 30000,
  });
  await screenshot(page, "render-cancelled.png");
  writeFileSync(
    resolve(state().run, "preview-browser-evidence.json"),
    JSON.stringify(
      {
        asset: p.assets[0],
        actualProxyReady: true,
        actualRetryJobSucceeded: true,
        simulatedInitialPlaybackError: true,
        renderCancelled: true,
        syntheticFixture: true,
      },
      null,
      2,
    ),
  );
});
