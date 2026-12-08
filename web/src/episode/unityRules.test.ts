import { describe, expect, it } from "vitest";
import { firstPick, nameProblem, pickVersion, targetPath, templatesOf, unityAsk, type UnityOptions } from "./unityRules";

const t = (id: string, label: string) => ({ id, label, note: `${label} 설명`, unity: id });
const OPTIONS: UnityOptions = {
  available: true, folder: "D:\\게임", message: "",
  versions: [
    { version: "6000.4.0f1", label: "Unity 6.4", templates: [t("com.unity.template.2d", "2D"), t("com.unity.template.3d", "3D")] },
    { version: "6000.3.22f1", label: "Unity 6.3", templates: [t("com.unity.template.universal-2d", "2D"), t("com.unity.template.urp-blank", "3D"), t("com.unity.template.hdrp-blank", "3D 고화질")] },
  ],
};

describe("새 유니티 프로젝트: the form's rules", () => {
  it("폴더 이름이 될 수 없는 이름은 왜 안 되는지 말한다", () => {
    expect(nameProblem("  달빛 점프 2  ")).toBe("");
    expect(nameProblem("My.Game_v2")).toBe("");
    expect(nameProblem("   ")).toBe("프로젝트 이름을 써 주세요.");
    expect(nameProblem("가".repeat(61))).toBe("프로젝트 이름은 60자 안으로 써 주세요.");
    expect(nameProblem("가".repeat(60))).toBe("");
    for (const bad of ["a/b", "a\\b", "what?", "a:b", "a\tb"]) expect(nameProblem(bad)).toContain("쓸 수 없어요");
    for (const bad of ["-rf", "--open", ".hidden", "game."]) expect(nameProblem(bad)).toContain("점이나 빈칸으로 끝나지 않게");
    for (const bad of ["con", "NUL", "LPT1.game", "com9"]) expect(nameProblem(bad)).toContain("Windows가 쓰는 이름");
    expect(nameProblem("console")).toBe("");
  });

  it("만들어질 폴더를 위치를 쓴 방식대로 잇는다", () => {
    expect(targetPath("D:\\게임", " 달빛 점프 ")).toBe("D:\\게임\\달빛 점프");
    expect(targetPath("D:\\게임\\", "달빛")).toBe("D:\\게임\\달빛");
    expect(targetPath("C:/games/", "moon")).toBe("C:/games/moon");
    expect(targetPath("", "moon")).toBe("");
    expect(targetPath("D:\\게임", "  ")).toBe("");
  });

  it("처음에는 가장 새 버전과 2D가 골라져 있다", () => {
    expect(firstPick(OPTIONS)).toEqual({ version: "6000.4.0f1", template: "com.unity.template.2d" });
    expect(firstPick({ ...OPTIONS, versions: [] })).toBeNull();
  });

  it("버전을 바꿔도 고른 종류는 그대로다", () => {
    const pick = { version: "6000.4.0f1", template: "com.unity.template.3d" };
    expect(pickVersion(OPTIONS, pick, "6000.3.22f1")).toEqual({ version: "6000.3.22f1", template: "com.unity.template.urp-blank" });
    // a kind the other Editor does not have falls back to its first
    expect(pickVersion(OPTIONS, { version: "6000.3.22f1", template: "com.unity.template.hdrp-blank" }, "6000.4.0f1")).toEqual({ version: "6000.4.0f1", template: "com.unity.template.2d" });
    expect(pickVersion(OPTIONS, pick, "2019.1.0f1")).toEqual(pick);   // a version that was not offered changes nothing
    expect(templatesOf(OPTIONS, pick).map((x) => x.label)).toEqual(["2D", "3D"]);
    expect(templatesOf(OPTIONS, null)).toEqual([]);
  });

  it("다 골랐을 때만 물어볼 것이 생긴다", () => {
    const pick = firstPick(OPTIONS);
    expect(unityAsk(null, null, "달빛", "D:\\게임")).toEqual({ ask: null, problem: "" });   // still reading what Unity has
    expect(unityAsk(OPTIONS, pick, "", "D:\\게임")).toEqual({ ask: null, problem: "" });   // an empty name is not scolded
    expect(unityAsk(OPTIONS, pick, "a/b", "D:\\게임").problem).toContain("쓸 수 없어요");
    expect(unityAsk(OPTIONS, pick, "달빛", "  ").problem).toBe("프로젝트를 만들 위치를 골라 주세요.");
    expect(unityAsk(OPTIONS, { version: "6000.4.0f1", template: "com.unity.template.hdrp-blank" }, "달빛", "D:\\게임").problem).toBe("유니티 버전과 기본 프로젝트를 골라 주세요.");
    expect(unityAsk(OPTIONS, pick, " 달빛 점프 ", " D:\\게임 ")).toEqual({
      ask: { name: "달빛 점프", version: "6000.4.0f1", template: "com.unity.template.2d", folder: "D:\\게임" }, problem: "",
    });
    const none: UnityOptions = { available: true, versions: [], folder: "D:\\게임", message: "이 PC에 설치된 유니티 에디터가 없어요." };
    expect(unityAsk(none, null, "달빛", "D:\\게임")).toEqual({ ask: null, problem: none.message });
  });
});
