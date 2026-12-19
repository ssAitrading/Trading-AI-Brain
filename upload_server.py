import hmac
import os
import threading
import time
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
import uvicorn

from processing_jobs import (
    ProcessingJobError, create_job, fail_job, get_job,
    list_recoverable_jobs, validate_job_source,
)
from learning_checkpoints import next_checkpoint_available_at

from resumable_upload import (
    DEFAULT_CHUNK_SIZE,
    MAX_CHUNK_SIZE,
    UploadError,
    create_upload_session,
    finalize_upload,
    get_upload_status,
    receive_upload_chunk,
)

app = FastAPI()
CHUNK_DIR = Path("upload_chunks")
VIDEO_DIR = Path("uploaded_videos")
CHUNK_DIR.mkdir(parents=True, exist_ok=True)
VIDEO_DIR.mkdir(parents=True, exist_ok=True)
_ACTIVE_JOB_IDS = set()
_ACTIVE_JOB_LOCK = threading.Lock()
UPLOAD_TOKEN_ENV = "TRADING_AI_UPLOAD_TOKEN"
UPLOAD_TOKEN_HEADER = "x-upload-token"


def _is_upload_authorized(configured_token, supplied_token):
    """Require a configured high-entropy token and compare it in constant time."""
    return (
        isinstance(configured_token, str)
        and len(configured_token) >= 32
        and isinstance(supplied_token, str)
        and hmac.compare_digest(configured_token, supplied_token)
    )


@app.middleware("http")
async def require_upload_api_token(request, call_next):
    # The static page contains no lesson data; every API/docs route is protected.
    if request.url.path == "/" and request.method == "GET":
        return await call_next(request)
    configured_token = os.environ.get(UPLOAD_TOKEN_ENV, "")
    if len(configured_token) < 32:
        return JSONResponse(
            status_code=503,
            content={"detail": "Upload API is locked: configure a random "
                               "TRADING_AI_UPLOAD_TOKEN (at least 32 characters)."},
        )
    supplied_token = request.headers.get(UPLOAD_TOKEN_HEADER, "")
    if not _is_upload_authorized(configured_token, supplied_token):
        return JSONResponse(status_code=401, content={"detail": "Unauthorized upload API request."})
    return await call_next(request)


def _recoverable_job_worker(job):
    """Recover only interrupted queued/running jobs with the unchanged source video."""
    job_id = job["job_id"]
    try:
        validate_job_source(job, job["video_path"])
        audio_track_index = job.get("audio_track_index", 0)
        extract_stage = next(
            (stage for stage in job.get("stages", [])
             if stage.get("stage_name") == "extract_audio"),
            None,
        )
        if extract_stage and isinstance(extract_stage.get("output"), dict):
            audio_track_index = extract_stage["output"].get(
                "audio_track_index", audio_track_index
            )
        _run_background_lesson(
            job["video_path"], job["lesson_name"], job_id, audio_track_index
        )
    except Exception as error:
        try:
            fail_job(job_id, f"Automatic recovery stopped safely: {error}")
        except ProcessingJobError:
            pass
    finally:
        with _ACTIVE_JOB_LOCK:
            _ACTIVE_JOB_IDS.discard(job_id)


@app.on_event("startup")
async def recover_interrupted_lesson_jobs():
    """Resume interrupted work after restart; never auto-loop permanently failed jobs."""
    for job in list_recoverable_jobs():
        status = job.get("status")
        if status not in {"queued", "running"}:
            if status != "failed" or job.get("current_stage") != "understand_strategies":
                continue
            checkpoint_db = (
                Path("lesson_output") / job["job_id"] / "strategy_clips"
                / "processing_jobs.sqlite3"
            )
            source_key = job.get("source_sha256")
            if not isinstance(source_key, str) or len(source_key) != 64:
                continue
            retry_at = next_checkpoint_available_at(
                source_key, db_path=checkpoint_db,
                workflows=[
                    "bilingual_translation",
                    "strategy_clip_analysis",
                    "strategy_episode_synthesis",
                ],
            )
            if retry_at is None:
                continue
        job_id = job["job_id"]
        with _ACTIVE_JOB_LOCK:
            if job_id in _ACTIVE_JOB_IDS:
                continue
            _ACTIVE_JOB_IDS.add(job_id)
        worker = threading.Thread(
            target=_recoverable_job_worker, args=(job,), daemon=True,
            name=f"lesson-recovery-{job_id[:8]}",
        )
        worker.start()


def _public_job_status(job):
    stages = [
        {
            "stage_name": stage["stage_name"],
            "status": stage["status"],
            "attempts": stage["attempts"],
            "error": stage.get("error"),
        }
        for stage in job["stages"]
    ]
    save_stage = next(
        (stage for stage in job["stages"] if stage["stage_name"] == "save_lesson"),
        None,
    )
    output = save_stage.get("output") if save_stage else None
    return {
        "job_id": job["job_id"],
        "status": job["status"],
        "current_stage": job.get("current_stage"),
        "error": job.get("error"),
        "completed_stages": job["completed_stages"],
        "next_stage": job["next_stage"],
        "lesson_id": output.get("lesson_id") if isinstance(output, dict) else None,
        "stages": stages,
    }


def _run_background_lesson(video_path, lesson_name, job_id, audio_track_index=0):
    """Run lesson work and wait on persisted item retry deadlines for transient learning failures."""
    try:
        while True:
            job = get_job(job_id)
            if not isinstance(job, dict):
                break
            if job.get("current_stage") == "understand_strategies":
                checkpoint_db = (
                    Path("lesson_output") / job_id / "strategy_clips"
                    / "processing_jobs.sqlite3"
                )
                source_key = job.get("source_sha256")
                if isinstance(source_key, str) and len(source_key) == 64:
                    next_at = next_checkpoint_available_at(
                        source_key, db_path=checkpoint_db,
                        workflows=[
                            "bilingual_translation",
                            "strategy_clip_analysis",
                            "strategy_episode_synthesis",
                        ],
                    )
                    if next_at is not None and next_at > time.time():
                        time.sleep(next_at - time.time())

            from lesson_job_runner import process_lesson_resumable
            market_type = job.get("market_type", "binary_options_live")
            success, message, active_job_id = process_lesson_resumable(
                video_path, lesson_name, market_type, job_id,
                audio_track_index=audio_track_index,
            )
            if success:
                break

            failed_job = get_job(job_id)
            if not isinstance(failed_job, dict) or failed_job.get("current_stage") != "understand_strategies":
                fail_job(active_job_id or job_id, message)
                break
            checkpoint_db = (
                Path("lesson_output") / job_id / "strategy_clips"
                / "processing_jobs.sqlite3"
            )
            source_key = failed_job.get("source_sha256")
            next_at = (
                next_checkpoint_available_at(
                    source_key, db_path=checkpoint_db,
                    workflows=[
                        "bilingual_translation",
                        "strategy_clip_analysis",
                        "strategy_episode_synthesis",
                    ],
                )
                if isinstance(source_key, str) and len(source_key) == 64
                else None
            )
            if next_at is None:
                fail_job(active_job_id or job_id, message)
                break
            if next_at > time.time():
                time.sleep(next_at - time.time())
    except Exception as error:
        try:
            fail_job(job_id, str(error))
        except ProcessingJobError:
            pass
    finally:
        with _ACTIVE_JOB_LOCK:
            _ACTIVE_JOB_IDS.discard(job_id)


PAGE = """
<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>Trading AI Brain</title>
<style>body{font-family:Arial;max-width:700px;margin:50px auto;padding:20px}button{padding:12px 20px;cursor:pointer}progress{width:100%;height:25px}</style></head>
<body>
<h1>🧠 Trading AI Brain</h1><h2>Teacher Lesson Video Upload</h2>
<label>Lesson Name</label><br><br>
<input id="lesson" value="Trading Lesson" style="width:100%;padding:10px"><br><br>
<label>Existing Processing Job ID (resume with the same original video; leave blank for a new lesson)</label><br><br>
<input id="jobid" placeholder="Paste Job ID to resume" style="width:100%;padding:10px"><br><br>
<button type="button" onclick="clearProcessingJob()">Start New Lesson / Clear Saved Job ID</button><br><br>
<label>Teacher lesson type</label><br><br><select id="market">
<option value="binary_options_live" selected>Live Binary Options</option>
<option value="forex">Live Forex (review-only source)</option>
</select><br><br>
<p>Trading AI Brain is a Binary Options signal system. Choose Live Binary Options for lessons intended to teach its strategies. Forex-source lessons are quarantined for human review only and are not automatically converted into Binary Options rules or signals. OTC is prohibited.</p>
<input type="file" id="video" accept=".mp4,.mov,.avi,.mkv,.webm"><br><br>
<label>Audio track (select Urdu or English before processing)</label><br><br>
<select id="audio-track" disabled><option value="">Choose an uploaded video first</option></select><br><br>
<label>Or use a video already stored in Codespaces</label><br><br>
<select id="existing-video"><option value="">Loading uploaded videos...</option></select>
<button type="button" onclick="useExistingVideo()">Use Existing Video</button><br><br>
<button id="upload" onclick="uploadVideo()">Upload / Resume Video</button>
<p id="status">Choose a video to begin.</p><progress id="progress" value="0" max="100"></progress><br><br>
<button id="process" onclick="processVideo()" disabled>Process Lesson Video</button>
<script>
let uploadedFilename = "";
const CHUNK_SIZE = 1048576;
// Keep the secret in this browser tab only; never write it to localStorage.
const nativeFetch = window.fetch.bind(window);
window.fetch = async function(input, init={}) {
 let token = sessionStorage.getItem("trading-ai-upload-token");
 if (!token) {
  token = prompt("Enter your private Trading AI upload access token (set TRADING_AI_UPLOAD_TOKEN on the server):");
  if (!token) throw new Error("Private upload token is required.");
  sessionStorage.setItem("trading-ai-upload-token", token);
 }
 const headers = new Headers(init.headers || {});
 headers.set("X-Upload-Token", token);
 const response = await nativeFetch(input, {...init, headers});
 if (response.status === 401) {
  sessionStorage.removeItem("trading-ai-upload-token");
  throw new Error("Upload token rejected. Reload the page and enter the correct token.");
 }
 return response;
};
function sessionKey(file){return "trading-ai-upload:"+[file.name,file.size,file.lastModified].join(":")}
async function sha256Hex(blob){
 const digest=await crypto.subtle.digest("SHA-256",await blob.arrayBuffer());
 return Array.from(new Uint8Array(digest),byte=>byte.toString(16).padStart(2,"0")).join("");
}
async function apiError(response){let detail=await response.text();try{detail=JSON.parse(detail).detail||detail}catch(_){}throw new Error(detail||"Upload request failed")}
async function uploadVideo(){
 const file=document.getElementById("video").files[0],status=document.getElementById("status"),progress=document.getElementById("progress");
 const uploadButton=document.getElementById("upload"),processButton=document.getElementById("process");
 if(!file){status.textContent="Please choose a video first.";return}
 uploadButton.disabled=true;processButton.disabled=true;
 const key=sessionKey(file);let uploadId=localStorage.getItem(key),state=null;
 try{
  if(uploadId){
   const check=await fetch("/api/uploads/"+encodeURIComponent(uploadId));
   if(check.ok){state=await check.json();const cleanName=file.name.replace(/\\/g,"/").split("/").pop();
    if(state.expected_size!==file.size||state.filename!==cleanName){state=null;uploadId=null;localStorage.removeItem(key)}
   }else{uploadId=null;localStorage.removeItem(key)}
  }
  if(!state){
   const start=await fetch("/api/uploads",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({filename:file.name,expected_size:file.size,chunk_size:CHUNK_SIZE})});
   if(!start.ok)await apiError(start);state=await start.json();uploadId=state.upload_id;localStorage.setItem(key,uploadId);
   state.expected_size=file.size;state.missing_chunks=Array.from({length:state.total_chunks},(_,i)=>i);
  }
  if(state.received_chunks&&state.received_chunks.length){
   for(const i of state.received_chunks){
    const chunk=file.slice(i*CHUNK_SIZE,Math.min((i+1)*CHUNK_SIZE,file.size));
    const localHash=await sha256Hex(chunk);
    if(localHash!==state.received_chunk_hashes[String(i)]){
     localStorage.removeItem(key);
     throw new Error("Selected file content differs from the saved upload. Press Upload / Resume again to start a fresh upload.");
    }
   }
  }
  if(state.status==="completed"){
   const finish=await fetch("/api/uploads/"+uploadId+"/finish",{method:"POST"});if(!finish.ok)await apiError(finish);
   const result=await finish.json();uploadedFilename=result.filename;progress.value=100;
   await loadAudioTracks(uploadedFilename);
   status.textContent="Video already uploaded and verified. Select the correct audio track before processing.";return;
  }
  const missing=new Set(state.missing_chunks),total=state.total_chunks;
  for(let i=0;i<total;i++){if(!missing.has(i))continue;
   const chunk=file.slice(i*CHUNK_SIZE,Math.min((i+1)*CHUNK_SIZE,file.size));
   const response=await fetch("/api/uploads/"+uploadId+"/chunks/"+i,{method:"POST",body:chunk});
   if(!response.ok)await apiError(response);progress.value=((i+1)/total)*100;
   status.textContent="Uploading: "+(i+1)+" / "+total+" parts";
  }
  const finish=await fetch("/api/uploads/"+uploadId+"/finish",{method:"POST"});if(!finish.ok)await apiError(finish);
  const result=await finish.json();uploadedFilename=result.filename;
  await loadAudioTracks(uploadedFilename);
  status.textContent="Video uploaded and integrity-checked. Select the correct audio track before processing.";
 }catch(error){status.textContent="Upload paused. Select the same file and press Upload / Resume. "+error.message}
 finally{uploadButton.disabled=false}
}
async function loadExistingVideos(){
 const selector=document.getElementById("existing-video");
 try{
  const response=await fetch("/api/videos");if(!response.ok)await apiError(response);
  const result=await response.json();selector.innerHTML="";
  const placeholder=document.createElement("option");placeholder.value="";placeholder.textContent="Choose an uploaded video";selector.appendChild(placeholder);
  for(const item of result.videos||[]){
   const option=document.createElement("option");option.value=item.filename;
   option.textContent=item.filename+" ("+(item.size_mb||"?")+" MB)";selector.appendChild(option);
  }
  if(!result.videos||!result.videos.length)placeholder.textContent="No videos currently stored in Codespaces";
 }catch(error){selector.innerHTML='<option value="">Could not list uploaded videos</option>'}
}
async function useExistingVideo(){
 const filename=document.getElementById("existing-video").value;
 if(!filename)return;
 uploadedFilename=filename;
 try{
  await loadAudioTracks(filename);
  document.getElementById("status").textContent="Existing Codespaces video selected. Choose the correct audio track; no re-upload is needed.";
 }catch(error){uploadedFilename="";document.getElementById("status").textContent="Could not load audio tracks: "+error.message;}
}
async function loadAudioTracks(filename){
 const selector=document.getElementById("audio-track"),processButton=document.getElementById("process");
 selector.disabled=true;selector.innerHTML="";
 const response=await fetch("/api/audio-tracks/"+encodeURIComponent(filename));
 if(!response.ok)await apiError(response);
 const result=await response.json();
 if(!Array.isArray(result.tracks)||result.tracks.length===0)throw new Error("No selectable audio tracks were found.");
 for(const track of result.tracks){
  const option=document.createElement("option");option.value=String(track.track_index);
  option.textContent=track.label;selector.appendChild(option);
 }
 selector.disabled=false;processButton.disabled=false;
}
loadExistingVideos();
const jobInput=document.getElementById("jobid");
jobInput.value=localStorage.getItem("trading-ai-processing-job")||"";
jobInput.addEventListener("change",()=>localStorage.setItem("trading-ai-processing-job",jobInput.value.trim()));
function clearProcessingJob(){
 jobInput.value="";localStorage.removeItem("trading-ai-processing-job");
 document.getElementById("status").textContent="Saved Job ID cleared. The next processing run will create a new lesson.";
 document.getElementById("process").disabled=!uploadedFilename;
}
async function pollJob(jobId){
 const status=document.getElementById("status"),processButton=document.getElementById("process"),progress=document.getElementById("progress");
 try{
  const response=await fetch("/api/jobs/"+encodeURIComponent(jobId));
  if(response.status===404){status.textContent="Processing Job ID not found. Check the ID and reselect the original video.";processButton.disabled=false;return}
  if(!response.ok)throw new Error("Status request failed");
  const job=await response.json();
  const completed=job.completed_stages.length, total=job.stages.length;
  progress.value=total?completed/total*100:0;
  const active=job.stages.find(stage=>stage.status==="running");
  if(job.status==="completed"){
   progress.value=100;status.textContent="Lesson processing completed. Lesson ID: "+(job.lesson_id||"saved");
   processButton.disabled=true;return;
  }
  if(job.status==="failed"){
   status.textContent="Processing paused/failed at "+(job.current_stage||job.next_stage||"startup")+". "+(job.error||"Check the Job ID and resume with the same video.");
   processButton.disabled=false;return;
  }
  if((job.status==="queued"||job.status==="running")&&!job.worker_active){
   status.textContent="Processing worker is no longer active. Select the same original video and press Process to resume this Job ID.";
   processButton.disabled=false;return;
  }
  status.textContent="Processing "+completed+"/"+total+" stages. "+(active?active.stage_name:"Preparing next stage")+". Job ID: "+jobId;
  setTimeout(()=>pollJob(jobId),2000);
 }catch(error){
  status.textContent="Connection interrupted. Processing may continue; reconnecting to Job ID "+jobId+"...";
  setTimeout(()=>pollJob(jobId),4000);
 }
}
async function processVideo(){
 const lesson=document.getElementById("lesson").value;
 const jobId=jobInput.value.trim();
 const market=document.getElementById("market").value;
 if(!uploadedFilename)return;
 const processButton=document.getElementById("process");
 processButton.disabled=true;document.getElementById("status").textContent="Starting resumable processing...";
 try{
  const audioTrackIndex=Number(document.getElementById("audio-track").value);
  if(!Number.isInteger(audioTrackIndex)||audioTrackIndex<0)throw new Error("Select an audio track before processing.");
  const url="/process?filename="+encodeURIComponent(uploadedFilename)+"&lesson_name="+encodeURIComponent(lesson)+"&market_type="+encodeURIComponent(market)+"&job_id="+encodeURIComponent(jobId)+"&audio_track_index="+encodeURIComponent(audioTrackIndex);
  const response=await fetch(url,{method:"POST"}),result=await response.json();
  if(!response.ok)throw new Error(result.detail||"Processing could not start");
  if(result.job_id){jobInput.value=result.job_id;localStorage.setItem("trading-ai-processing-job",result.job_id);pollJob(result.job_id)}
 }catch(error){document.getElementById("status").textContent="Processing error: "+error.message;processButton.disabled=false}
}
</script></body></html>
"""

@app.get("/", response_class=HTMLResponse)
async def home():
    return PAGE

@app.get("/api/audio-tracks/{filename}")
async def audio_tracks(filename: str):
    safe_name = os.path.basename(filename)
    video_path = VIDEO_DIR / safe_name
    if not video_path.is_file():
        raise HTTPException(404, "Uploaded video not found.")
    try:
        from video_processor import list_audio_tracks
        return {"filename": safe_name, "tracks": list_audio_tracks(str(video_path))}
    except Exception as error:
        raise HTTPException(400, f"Audio track inspection failed: {error}")

@app.get("/api/videos")
async def list_uploaded_videos():
    videos = []
    for path in sorted(VIDEO_DIR.iterdir()):
        if path.is_file() and path.suffix.casefold() in {".mp4", ".mov", ".mkv", ".avi", ".webm"}:
            size_mb = round(path.stat().st_size / (1024 * 1024), 1)
            videos.append({"filename": path.name, "size_bytes": path.stat().st_size, "size_mb": size_mb})
    return {"videos": videos}

@app.post("/api/uploads")
async def start_upload(request: Request):
    try:
        payload = await request.json()
        return create_upload_session(
            CHUNK_DIR, payload.get("filename"), payload.get("expected_size"),
            payload.get("chunk_size", DEFAULT_CHUNK_SIZE), payload.get("expected_sha256")
        )
    except (UploadError, TypeError, AttributeError) as error:
        raise HTTPException(400, str(error))

@app.get("/api/uploads/{upload_id}")
async def upload_status(upload_id: str):
    try:
        return get_upload_status(CHUNK_DIR, upload_id)
    except UploadError as error:
        raise HTTPException(404, str(error))

@app.post("/api/uploads/{upload_id}/chunks/{chunk_index}")
async def upload_chunk(upload_id: str, chunk_index: int, request: Request):
    try:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except (TypeError, ValueError):
                raise HTTPException(400, "Invalid chunk Content-Length.")
            if declared_length <= 0 or declared_length > MAX_CHUNK_SIZE:
                raise HTTPException(413, "Upload chunks may not exceed 1 MiB.")
        body = bytearray()
        async for part in request.stream():
            body.extend(part)
            if len(body) > MAX_CHUNK_SIZE:
                raise HTTPException(413, "Upload chunks may not exceed 1 MiB.")
        if not body:
            raise HTTPException(400, "Upload chunk cannot be empty.")
        return receive_upload_chunk(CHUNK_DIR, upload_id, chunk_index, bytes(body))
    except UploadError as error:
        raise HTTPException(400, str(error))

@app.post("/api/uploads/{upload_id}/finish")
async def finish_resumable_upload(upload_id: str):
    try:
        return finalize_upload(CHUNK_DIR, VIDEO_DIR, upload_id)
    except UploadError as error:
        raise HTTPException(400, str(error))

@app.post("/process")
async def process_video(
    filename: str,
    lesson_name: str,
    market_type: str,
    background_tasks: BackgroundTasks,
    job_id: str = "",
    audio_track_index: int = 0,
):
    safe_name = os.path.basename(filename)
    video_path = VIDEO_DIR / safe_name
    if not video_path.is_file():
        raise HTTPException(404, "Video not found")
    if not isinstance(market_type, str) or market_type.casefold().strip() not in (
        "forex", "binary_options_live"
    ):
        raise HTTPException(400, "Choose a Live Forex or Live Binary Options source lesson; OTC is prohibited.")
    market_type = market_type.casefold().strip()
    if isinstance(audio_track_index, bool) or audio_track_index < 0:
        raise HTTPException(400, "Audio track index must be non-negative.")
    try:
        from video_processor import list_audio_tracks
        available_tracks = list_audio_tracks(str(video_path))
    except Exception as error:
        raise HTTPException(400, f"Could not inspect video audio tracks: {error}")
    if audio_track_index >= len(available_tracks):
        raise HTTPException(400, "Selected audio track does not exist in this video.")

    try:
        if job_id.strip():
            job = get_job(job_id.strip())
            if job is None:
                raise HTTPException(404, "Processing Job ID was not found.")
            job_id = job["job_id"]
        else:
            job = create_job(
                str(video_path), lesson_name, market_type=market_type,
                audio_track_index=audio_track_index,
            )
            job_id = job["job_id"]
        if job.get("market_type", "binary_options_live") != market_type:
            raise HTTPException(409, "Selected source market does not match this saved Job ID. Resume with its original market selection.")
        saved_audio_index = job.get("audio_track_index", 0)
        extract_stage = next(
            (stage for stage in job.get("stages", [])
             if stage.get("stage_name") == "extract_audio"),
            None,
        )
        if extract_stage and isinstance(extract_stage.get("output"), dict):
            saved_audio_index = extract_stage["output"].get(
                "audio_track_index", saved_audio_index
            )
        if saved_audio_index != audio_track_index:
            raise HTTPException(409, "Selected audio track does not match this saved Job ID.")
    except ProcessingJobError as error:
        raise HTTPException(400, str(error))

    if job["status"] == "completed":
        from completed_job_integrity import verify_completed_job
        try:
            lesson_id = verify_completed_job(job, job_id)
        except Exception as error:
            raise HTTPException(409, str(error))
        return {
            "status": "completed",
            "message": f"Lesson already completed. Lesson ID: {lesson_id}",
            "job_id": job_id,
        }

    with _ACTIVE_JOB_LOCK:
        if job_id in _ACTIVE_JOB_IDS:
            return _public_job_status(get_job(job_id))
        _ACTIVE_JOB_IDS.add(job_id)

    try:
        background_tasks.add_task(
            _run_background_lesson, str(video_path), lesson_name, job_id,
            audio_track_index
        )
    except Exception:
        with _ACTIVE_JOB_LOCK:
            _ACTIVE_JOB_IDS.discard(job_id)
        raise

    return {
        "status": "queued",
        "message": "Processing accepted. Keep this Job ID to check progress or resume later.",
        "job_id": job_id,
    }


@app.get("/api/jobs/{job_id}")
async def processing_job_status(job_id: str):
    try:
        job = get_job(job_id)
    except ProcessingJobError as error:
        raise HTTPException(400, str(error))
    if job is None:
        raise HTTPException(404, "Processing Job ID was not found.")
    result = _public_job_status(job)
    with _ACTIVE_JOB_LOCK:
        result["worker_active"] = job_id in _ACTIVE_JOB_IDS
    return result

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
