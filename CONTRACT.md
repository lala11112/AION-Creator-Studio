# Creator Studio interface contract
Approved goal: GOAL.md. Root integrator owns this contract and server/store/jobs. Agents own only their assigned modules and tests. All paths below are relative to tools/creator-studio.

## Layout
studio/{store.py,server.py,jobs.py,media.py,ai.py,youtube.py}; web/ React+TypeScript; tests/ Python unittest; launch.py.
Python modules use stdlib except optional installed faster-whisper and google API library. Python 3.11. Import studio via app root in sys.path.

## Project JSON v1
{id,title,mode:"script"|"highlight",revision:int,createdAt,updatedAt,style:{fontFamily:"Malgun Gothic",fontSize:48,captionColor:"#ffffff",captionPosition:"bottom",stroke:3,voiceVolume:1,originalVolume:0.3,bgmVolume:0.16},scenes:[],assets:[],bgmAssetId:null,highlights:[],exports:[]}
Scene: {id,title,script,description,shotPrompt,status:"planned"|"filmed"|"edited",included:true,duration:6,videoIn:0,videoOut:null,videoAssetId:null,voiceAssetId:null,imageAssetId:null,storyboards:[],captions:[]}
Storyboard: {id,assetId,prompt,provider,createdAt}; selected imageAssetId sets active board. Keep old images.
Caption: {id,start:0,end:4,text:"..."}, in SCENE-local seconds.
Asset public: {id,name,kind:"video"|"audio"|"image",relativePath,size,duration?,width?,height?,audioStreams?}. resolve_asset(id) returns local Path; no absolute paths in API.
Audio streams are an array of metadata, with ordinal for selection. Optional scene.audioStream/voiceAudioStream and project.bgmAudioStream default to0. Browser preview uses the default track; render/ASR use the selected ordinal.
Optional style notes cutNotes/compositionNotes/captionNotes/referenceNotes and referenceImages:[{id,name,url}] are saved/reused across projects. POST /api/style-references?name= accepts a raw image up to20MB, GET /style-media/:id serves it. Generation uses only the selected references.
Optional asset.previewNeeded/previewReady/previewRelativePath describe a browser proxy. Source resolution always returns the immutable original, while GET /media may serve the prepared proxy.
Highlight: {id,start,end,title,reason,sourceAssetId,included:false}. Adopt creates scene clip with videoIn/videoOut, duration end-start.

## Media owned interface
MediaEngine(ffmpeg=None,ffprobe=None,config_path=None)
probe(path:Path)->dict duration,width,height,audioStreams etc.
render(project:dict,resolve_asset:Callable,output_dir:Path,progress=None,cancel=None)->dict path,duration,validation. progress(fraction:float,message:str). cancel threading.Event. Output new file, never overwrite inputs.
transcribe(path:Path,output_dir:Path,progress=None,cancel=None,audio_stream=0)->dict segments:[{start,end,text}],engine. Local only; no fake transcript. Optional dependency absence is friendly failure.
preview(path:Path,output_dir:Path,progress=None,cancel=None)->dict path,duration,validation. Unique H264/AAC browser proxy; original preserved. POST /api/projects/:id/preview {assetId} creates a job. Incompatible imports automatically return an optional job alongside asset/project.

## AI owned interface
AIService(config:dict,data_root:Path)
status()->dict provider,available,version?,capabilities:{planning,image,highlights},message; normal Codex login status only, no auth file extraction.
plan_scene(scene:dict,style:dict,progress=None,cancel=None)->dict description,shotPrompt (preserve script).
generate_image(prompt:str,output_dir:Path,references:list[Path]|None=None,progress=None,cancel=None)->dict path,provider,generationId?,actual:true.
suggest_highlights(transcript:list[dict],style:dict,progress=None,cancel=None)->list {start,end,title,reason}.
config provider "codex"|"api", codexPath optional, model optional (per-run only), apiKey optional in-memory, apiBase optional restricted to official provider, apiModel optional. NEVER automatic provider fallback. Actual generation requested/authorized under existing normal Codex account; no paid API calls.

## YouTube owned interface
YouTubeService(state_dir:Path,config:dict|None=None)
status()->dict connected,message,channel?.
inventory()->dict channel:{id,title,...},videos:[{id,title,thumbnail,publishedAt,viewCount,likeCount,commentCount,privacyStatus}],fetchedAt.
connect(client_path:Path,progress=None,cancel=None)->dict; new OAuth persistent authorization NOT run by agent (implement UI flow only).
disconnect()->dict removes only THIS app managed credential/cache files, not existing originals.
prepare_upload(video_path:Path,metadata:dict)->dict confirmationToken,channel,metadata,fileFingerprint (no network mutation).
upload(video_path:Path,metadata:dict,confirmation_token:str,progress=None,cancel=None)->dict videoId,url,status; resumable checkpoint persist, query uncertain state before repeat.
metadata title,description,privacyStatus(private default),madeForKids:bool,containsSyntheticMedia:bool. Enforce explicit choices and channel match; video only (thumbnail/captions optional).
Read-only existing connection reuse may use original youtube_admin through normal functions WITHOUT moving/exposing creds; do not execute real upload/connect or modify old OAuth config. Scoped permissions and cache policy documented.

## HTTP UI contract
GET /api/bootstrap => {projects:[summaries],styles:[],settings:{provider,codexPath?,model?,apiConfigured},capabilities:{...},youtube:{...}}
POST /api/projects {title,mode} => project
GET /api/projects/:id => project
PUT /api/projects/:id {project,expectedRevision} => saved project (409 conflict)
POST /api/projects/:id/assets?name=encoded&kind=... raw File bytes => {asset,project}; max configured upload, streams; assets source stays local.
POST /api/projects/:id/import {path} => {asset,project}; local explicit file selection typed path. Optional UI may use file upload only.
GET /media/:projectId/:assetId => bytes with Range
POST /api/projects/:id/scene-plan {sceneId} => {job}
POST /api/projects/:id/storyboard {sceneId,prompt?,referenceAssetIds?} => {job}
POST /api/projects/:id/transcribe {sceneId?,assetId?,audioStream?} => {job}
POST /api/projects/:id/highlights {assetId,transcript?} => {job}
POST /api/projects/:id/render {} => {job}
GET /api/jobs/:id => job {id,kind,status:"queued"|"running"|"succeeded"|"failed"|"cancelled",progress,message,result?,error?}
POST /api/jobs/:id/cancel {} => job
GET /api/exports/:projectId/:exportId => video Range; GET adds ?download=1 for attachment
POST /api/styles {name,style} => style record; GET /api/styles => records
PUT /api/settings {provider,codexPath?,model?,apiKey?} => redacted settings
GET /api/youtube => status; GET /api/youtube/inventory => inventory
POST /api/youtube/connect {clientPath} => job (explicit user action only)
POST /api/youtube/disconnect {} => status
POST /api/projects/:id/upload/prepare {exportId,metadata} => preparation
POST /api/projects/:id/upload {exportId,metadata,confirmationToken} => job (explicit final click only)
Job success updates project atomically; UI re-fetch project. Server errors {error:string,code?:string}. All JSON response top-level has requested object, not redundant envelope except stated. Backend authenticates loopback session, origin, Host; no public listener. Server launcher emits URL after starting; UI served from web/dist.

