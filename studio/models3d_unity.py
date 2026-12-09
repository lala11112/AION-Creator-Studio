"""The C# the app puts into a game next to its 3D models (models3d.py), so a model is ready to use the moment Unity
has imported it:

  Assets/Models3D/Runtime/ModelClips.cs     plays a character's moves by name (no Animator Controller to draw)
  Assets/Models3D/Editor/ModelsImport.cs    sets how the model files are imported and builds one prefab per model:
                                            feet on the ground, as tall as asked, facing forward

Both are the app's own files: placing the models again writes them again.
"""

RUNTIME_ASMDEF = '''{
    "name": "Aion.Models3D",
    "rootNamespace": "Aion.Models3D",
    "references": [],
    "autoReferenced": true
}
'''

MODEL_CLIPS = '''using System;
using UnityEngine;
using UnityEngine.Animations;
using UnityEngine.Playables;

namespace Aion.Models3D
{
    /// <summary>
    /// 딸깍 PD가 넣은 파일이에요. 3D 캐릭터의 움직임을 이름으로 틀어요: Play("Attack").
    /// 모델을 다시 넣으면 이 파일도 다시 써요. 고칠 것이 있으면 게임 쪽 스크립트에서 감싸서 써요.
    /// </summary>
    [DisallowMultipleComponent]
    public sealed class ModelClips : MonoBehaviour
    {
        [Serializable]
        public struct Entry
        {
            public string name;
            public AnimationClip clip;
            public bool loop;
        }

        public Entry[] clips = Array.Empty<Entry>();
        [Tooltip("켜질 때 바로 트는 움직임 (비우면 틀지 않아요)")]
        public string playOnStart = "";
        public Animator animator;

        PlayableGraph graph;
        AnimationMixerPlayable mixer;
        readonly AnimationClipPlayable[] slots = new AnimationClipPlayable[2];
        int active = -1;
        int current = -1;
        float fade;
        float fadeLeft;

        /// <summary>지금 트는 움직임의 이름. 없으면 빈 글자.</summary>
        public string Current => current >= 0 ? clips[current].name : "";

        /// <summary>지금 움직임이 시작한 뒤 흐른 시간(초).</summary>
        public float Seconds => active >= 0 && slots[active].IsValid() ? (float)slots[active].GetTime() : 0f;

        /// <summary>지금 움직임이 얼마나 지났는지 0~1. 반복하는 움직임은 한 바퀴 안에서의 자리.</summary>
        public float Normalized
        {
            get
            {
                float length = current >= 0 && clips[current].clip != null ? clips[current].clip.length : 0f;
                if (length <= 0f) return 1f;
                return clips[current].loop ? Mathf.Repeat(Seconds, length) / length : Mathf.Clamp01(Seconds / length);
            }
        }

        /// <summary>반복하지 않는 움직임이 끝까지 갔는지.</summary>
        public bool Finished => current < 0 || (!clips[current].loop && Normalized >= 1f);

        public bool Has(string clipName) => Find(clipName) >= 0;

        /// <summary>움직임의 길이(초). 없으면 0.</summary>
        public float Length(string clipName)
        {
            int index = Find(clipName);
            return index >= 0 && clips[index].clip != null ? clips[index].clip.length : 0f;
        }

        /// <summary>이름으로 움직임을 틀어요. fadeSeconds 동안 앞 움직임과 섞여요. 없는 이름이면 false.</summary>
        public bool Play(string clipName, float fadeSeconds = 0.12f, float speed = 1f, bool restart = true)
        {
            int index = Find(clipName);
            if (index < 0 || clips[index].clip == null || !isActiveAndEnabled) return false;
            if (!Ready()) return false;
            if (!restart && index == current)
            {
                slots[active].SetSpeed(speed);
                return true;
            }
            int next = active == 0 ? 1 : 0;
            if (slots[next].IsValid())
            {
                mixer.DisconnectInput(next);
                slots[next].Destroy();
            }
            var playable = AnimationClipPlayable.Create(graph, clips[index].clip);
            playable.SetApplyFootIK(false);
            playable.SetSpeed(speed);
            mixer.ConnectInput(next, playable, 0);
            slots[next] = playable;
            if (active < 0 || fadeSeconds <= 0f)
            {
                mixer.SetInputWeight(next, 1f);
                if (active >= 0) mixer.SetInputWeight(active, 0f);
                fadeLeft = 0f;
            }
            else
            {
                fade = fadeLeft = fadeSeconds;
                mixer.SetInputWeight(next, 0f);
            }
            active = next;
            current = index;
            return true;
        }

        /// <summary>지금 움직임의 빠르기 (1 = 원래 빠르기).</summary>
        public void SetSpeed(float speed)
        {
            if (active >= 0 && slots[active].IsValid()) slots[active].SetSpeed(speed);
        }

        /// <summary>이름이 같은 뼈(자식 Transform)를 찾아요. 예: Bone("RightHand"). 없으면 null.</summary>
        public Transform Bone(string boneName)
        {
            foreach (var child in GetComponentsInChildren<Transform>(true))
                if (string.Equals(child.name, boneName, StringComparison.OrdinalIgnoreCase)) return child;
            return null;
        }

        int Find(string clipName)
        {
            for (int i = 0; i < clips.Length; i++)
                if (string.Equals(clips[i].name, clipName, StringComparison.OrdinalIgnoreCase)) return i;
            return -1;
        }

        bool Ready()
        {
            if (graph.IsValid()) return true;
            if (animator == null) animator = GetComponentInChildren<Animator>();
            if (animator == null) return false;
            graph = PlayableGraph.Create("ModelClips " + name);
            graph.SetTimeUpdateMode(DirectorUpdateMode.GameTime);
            mixer = AnimationMixerPlayable.Create(graph, 2);
            var output = AnimationPlayableOutput.Create(graph, "ModelClips", animator);
            output.SetSourcePlayable(mixer);
            graph.Play();
            return true;
        }

        void OnEnable()
        {
            if (!string.IsNullOrEmpty(playOnStart)) Play(playOnStart, 0f);
        }

        void Update()
        {
            if (!graph.IsValid() || active < 0) return;
            if (fadeLeft > 0f)
            {
                fadeLeft -= Time.deltaTime;
                float weight = fade > 0f ? 1f - Mathf.Clamp01(fadeLeft / fade) : 1f;
                mixer.SetInputWeight(active, weight);
                int other = 1 - active;
                if (slots[other].IsValid()) mixer.SetInputWeight(other, 1f - weight);
            }
            var entry = clips[current];
            if (entry.loop && entry.clip != null && !entry.clip.isLooping && entry.clip.length > 0f
                && slots[active].GetTime() >= entry.clip.length)
                slots[active].SetTime(slots[active].GetTime() % entry.clip.length);
        }

        void OnDisable()
        {
            if (graph.IsValid()) graph.Destroy();
            active = -1;
            current = -1;
            fadeLeft = 0f;
        }
    }
}
'''

MODELS_IMPORT = '''using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;

namespace Aion.Models3D.EditorTools
{
    /// <summary>
    /// 딸깍 PD가 넣은 파일이에요. Assets/Models3D 아래의 모델 파일을 읽는 방법을 정하고,
    /// models.json에 적힌 모델마다 바로 쓸 수 있는 프리팹(<이름>/<이름>.prefab)을 만들어요.
    /// </summary>
    public sealed class ModelsImport : AssetPostprocessor
    {
        const string Root = "Assets/Models3D/";
        const string ListPath = "Assets/Models3D/models.json";

        [Serializable]
        class ClipInfo
        {
            public string name;
            public string file;
            public bool loop;
        }

        [Serializable]
        class ModelInfo
        {
            public string name;
            public string kind;
            public float height;
            public float turn;
            public string pivot;
            public string model;
            public ClipInfo[] animations;
        }

        [Serializable]
        class ModelList
        {
            public ModelInfo[] models;
        }

        static ModelList Read()
        {
            try
            {
                return JsonUtility.FromJson<ModelList>(File.ReadAllText(ListPath));
            }
            catch (Exception)
            {
                return null;
            }
        }

        public override uint GetVersion() => 1;

        static bool Mine(string path) => path.StartsWith(Root, StringComparison.OrdinalIgnoreCase);

        static bool ClipFile(string path) =>
            Path.GetFileName(path).StartsWith("anim_", StringComparison.OrdinalIgnoreCase);

        void OnPreprocessModel()
        {
            if (!Mine(assetPath) || !(assetImporter is ModelImporter importer)) return;
            importer.animationType = ModelImporterAnimationType.Generic;
            importer.importCameras = false;
            importer.importLights = false;
            importer.importBlendShapes = false;
            if (ClipFile(assetPath))
            {
                // A move's file repeats the whole character: only its motion is wanted.
                importer.materialImportMode = ModelImporterMaterialImportMode.None;
                importer.importAnimation = true;
            }
            else
            {
                importer.importAnimation = false;
            }
        }

        void OnPreprocessAnimation()
        {
            if (!Mine(assetPath) || !ClipFile(assetPath) || !(assetImporter is ModelImporter importer)) return;
            var found = importer.defaultClipAnimations;
            if (found == null || found.Length == 0) return;
            string clipName = Path.GetFileNameWithoutExtension(assetPath).Substring(5);
            var kept = found[0];
            kept.name = clipName;
            kept.loopTime = Loops(assetPath, clipName);
            importer.clipAnimations = new[] { kept };
        }

        static bool Loops(string path, string clipName)
        {
            var list = Read();
            if (list == null || list.models == null) return false;
            string folder = Path.GetFileName(Path.GetDirectoryName(path));
            foreach (var model in list.models)
            {
                if (model.name != folder || model.animations == null) continue;
                foreach (var clip in model.animations)
                    if (clip.name == clipName) return clip.loop;
            }
            return false;
        }

        static void OnPostprocessAllAssets(string[] imported, string[] deleted, string[] moved, string[] movedFrom)
        {
            bool mine = imported.Any(path => Mine(path) && !path.EndsWith(".prefab", StringComparison.OrdinalIgnoreCase)
                                             && !path.EndsWith(".cs", StringComparison.OrdinalIgnoreCase));
            if (!mine) return;
            EditorApplication.delayCall -= BuildNew;
            EditorApplication.delayCall += BuildNew;
        }

        static void BuildNew() => Build(false);

        [MenuItem("Tools/딸깍 PD/3D 모델 프리팹 다시 만들기")]
        public static void BuildAll() => Build(true);

        /// <summary>프리팹이 아직 없거나 모델 정보가 바뀐 것만(force면 전부) 만들어요. 만든 개수를 돌려줘요.</summary>
        public static int Build(bool force)
        {
            var list = Read();
            if (list == null || list.models == null) return 0;
            int built = 0;
            foreach (var model in list.models)
            {
                try
                {
                    if (BuildOne(model, force)) built++;
                }
                catch (Exception error)
                {
                    Debug.LogWarning("딸깍 PD: 3D 모델 " + model.name + "의 프리팹을 만들지 못했어요. " + error.Message);
                }
            }
            if (built > 0) AssetDatabase.SaveAssets();
            return built;
        }

        /// <summary>A file Unity read before this script was there (or before the list changed) is read once more.</summary>
        static void Again(string path, Func<ModelImporter, bool> stale)
        {
            if (AssetImporter.GetAtPath(path) is ModelImporter importer && stale(importer))
                AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceUpdate);
        }

        /// <summary>An FBX carries its pictures inside it, and Unity uses them only once they are files of their own:
        /// they go to <model>/Textures (once), and the model is read again so its material finds them.</summary>
        static void Unpack(string folder, string path)
        {
            if (!(AssetImporter.GetAtPath(path) is ModelImporter importer)) return;
            string textures = folder + "Textures";
            if (AssetDatabase.IsValidFolder(textures)) return;
            AssetDatabase.CreateFolder(folder.TrimEnd('/'), "Textures");
            if (!importer.ExtractTextures(textures)) return;
            AssetDatabase.Refresh();
            AssetDatabase.ImportAsset(path, ImportAssetOptions.ForceUpdate);
        }

        static AnimationClip ClipOf(string path)
        {
            return AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>()
                .FirstOrDefault(clip => !clip.name.StartsWith("__preview__", StringComparison.Ordinal));
        }

        static bool BuildOne(ModelInfo model, bool force)
        {
            string folder = Root + model.name + "/";
            string prefabPath = folder + model.name + ".prefab";
            Again(folder + model.model, importer => importer.animationType != ModelImporterAnimationType.Generic);
            Unpack(folder, folder + model.model);
            var asset = AssetDatabase.LoadAssetAtPath<GameObject>(folder + model.model);
            if (asset == null) return false;   // not imported yet (a .glb waits for the glTFast package)

            var entries = new List<ModelClips.Entry>();
            foreach (var info in model.animations ?? Array.Empty<ClipInfo>())
            {
                var clip = ClipOf(folder + info.file);
                if (clip != null && (clip.name != info.name || clip.isLooping != info.loop))
                {
                    Again(folder + info.file, importer => true);
                    clip = ClipOf(folder + info.file);
                }
                if (clip != null) entries.Add(new ModelClips.Entry { name = info.name, clip = clip, loop = info.loop });
            }
            string signature = string.Join("|", "2", model.name, model.kind, model.height.ToString("R"), model.turn.ToString("R"),
                model.pivot, model.model, string.Join(",", entries.Select(entry => entry.name + (entry.loop ? "+" : ""))));
            if (!force && File.Exists(prefabPath))
            {
                var existing = AssetImporter.GetAtPath(prefabPath);
                if (existing != null && existing.userData == signature) return false;
            }

            var root = new GameObject(model.name);
            try
            {
                var body = (GameObject)PrefabUtility.InstantiatePrefab(asset);
                body.name = "Model";
                body.transform.SetParent(root.transform, false);
                body.transform.localPosition = Vector3.zero;
                body.transform.localRotation = Quaternion.Euler(0f, model.turn, 0f) * body.transform.localRotation;
                bool character = model.kind == "character";
                var bounds = Measure(body);
                float size = character ? bounds.size.y : Mathf.Max(bounds.size.x, Mathf.Max(bounds.size.y, bounds.size.z));
                float scale = size > 0.00001f && model.height > 0f ? model.height / size : 1f;
                // The model's own origin is the prefab's origin here, so scaling it scales what was measured the same way.
                body.transform.localScale *= scale;
                var center = bounds.center * scale;
                float floor = (model.pivot == "center" ? bounds.center.y : bounds.min.y) * scale;
                body.transform.localPosition = new Vector3(-center.x, -floor, -center.z);

                if (character)
                {
                    var animator = body.GetComponentInChildren<Animator>();
                    if (animator == null) animator = body.AddComponent<Animator>();
                    animator.applyRootMotion = false;
                    animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
                    foreach (var skinned in body.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                        skinned.updateWhenOffscreen = true;
                    var clips = root.AddComponent<ModelClips>();
                    clips.animator = animator;
                    clips.clips = entries.ToArray();
                    // Standing comes first: a character put into a scene should not start out walking on the spot.
                    var standing = entries.FirstOrDefault(entry => entry.loop && entry.name != null
                        && (entry.name.IndexOf("idle", StringComparison.OrdinalIgnoreCase) >= 0
                            || entry.name.IndexOf("stance", StringComparison.OrdinalIgnoreCase) >= 0));
                    var first = standing.name != null ? standing : entries.FirstOrDefault(entry => entry.loop);
                    clips.playOnStart = first.name ?? "";
                }
                PrefabUtility.SaveAsPrefabAsset(root, prefabPath);
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(root);
            }
            var importer = AssetImporter.GetAtPath(prefabPath);
            if (importer != null)
            {
                importer.userData = signature;
                importer.SaveAndReimport();
            }
            return true;
        }

        /// <summary>The model's box in the world, from its points (a renderer's own box is not kept fresh outside Play mode).</summary>
        static Bounds Measure(GameObject body)
        {
            bool any = false;
            var bounds = new Bounds(Vector3.zero, Vector3.zero);
            var baked = new Mesh();
            try
            {
                foreach (var renderer in body.GetComponentsInChildren<Renderer>(true))
                {
                    Mesh mesh = null;
                    if (renderer is SkinnedMeshRenderer skinned && skinned.sharedMesh != null)
                    {
                        skinned.BakeMesh(baked, true);
                        mesh = baked;
                    }
                    else if (renderer.TryGetComponent<MeshFilter>(out var filter))
                    {
                        mesh = filter.sharedMesh;
                    }
                    if (mesh == null) continue;
                    var matrix = renderer.transform.localToWorldMatrix;
                    var box = mesh.bounds;
                    for (int corner = 0; corner < 8; corner++)
                    {
                        var point = box.center + Vector3.Scale(box.extents, new Vector3(
                            (corner & 1) == 0 ? -1f : 1f, (corner & 2) == 0 ? -1f : 1f, (corner & 4) == 0 ? -1f : 1f));
                        point = matrix.MultiplyPoint3x4(point);
                        if (!any)
                        {
                            bounds = new Bounds(point, Vector3.zero);
                            any = true;
                        }
                        else
                        {
                            bounds.Encapsulate(point);
                        }
                    }
                }
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(baked);
            }
            return bounds;
        }
    }
}
'''

FILES = (('Runtime/Aion.Models3D.asmdef', RUNTIME_ASMDEF), ('Runtime/ModelClips.cs', MODEL_CLIPS),
         ('Editor/ModelsImport.cs', MODELS_IMPORT))
