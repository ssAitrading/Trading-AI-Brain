import os
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
import uvicorn

from resumable_upload import (
    DEFAULT_CHUNK_SIZE,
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

PAGE = """
<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>Trading AI Brain</title>
<style>body{font-family:Arial;max-width:700px;margin:50px auto;padding:20px}button{padding:12px 20px;cursor:pointer}progress{width:100%;height:25px}</style></head>
<body>
<h1>🧠 Trading AI Brain</h1><h2>Teacher Lesson Video Upload</h2>
<label>Lesson Name</label><br><br>
<input id="lesson" value="Trading Lesson" style="width:100%;padding:10px"><br><br>
<label>Existing Processing Job ID (leave blank for a new lesson)</label><br><br>
<input id="jobid" placeholder="Paste Job ID to resume" style="width:100%;padding:10px"><br><br>
<label>Market</label><br><br><select id="market"><option value="forex">Normal Forex only</option></select><br><br>
<input type="file" id="video" accept=".mp4,.mov,.avi,.mkv,.webm"><br><br>
<button id="upload" onclick="uploadVideo()">Upload / Resume Video</button>
<p id="status">Choose a video to begin.</p><progress id="progress" value="0" max="100"></progress><br><br>
<button id="process" onclick="processVideo()" disabled>Process Lesson Video</button>
<script>
let uploadedFilename = "";
const CHUNK_SIZE = 1048576;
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
   status.textContent="Video already uploaded and verified. Ready to process.";processButton.disabled=false;return;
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
  status.textContent="Video uploaded and integrity-checked successfully!";processButton.disabled=false;
 }catch(error){status.textContent="Upload paused. Select the same file and press Upload / Resume. "+error.message}
 finally{uploadButton.disabled=false}
}
async function processVideo(){
 const lesson=document.getElementById("lesson").value;
 const jobId=document.getElementById("jobid").value.trim();
 const market=document.getElementById("market").value;
 if(!uploadedFilename)return;
 document.getElementById("process").disabled=true;document.getElementById("status").textContent="Processing lesson. Please wait...";
 try{const url="/process?filename="+encodeURIComponent(uploadedFilename)+"&lesson_name="+encodeURIComponent(lesson)+"&market_type="+encodeURIComponent(market)+"&job_id="+encodeURIComponent(jobId);
  const response=await fetch(url,{method:"POST"}),result=await response.json();
  if(!response.ok)throw new Error(result.detail||"Processing failed");
  if(result.job_id)document.getElementById("jobid").value=result.job_id;
  document.getElementById("status").textContent=result.message||"Lesson processing completed!";
 }catch(error){document.getElementById("status").textContent="Processing error: "+error.message;document.getElementById("process").disabled=false}
}
</script></body></html>
"""

@app.get("/", response_class=HTMLResponse)
async def home():
    return PAGE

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
        return receive_upload_chunk(CHUNK_DIR, upload_id, chunk_index, await request.body())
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
    market_type: str = "forex",
    job_id: str = "",
):
    safe_name = os.path.basename(filename)
    video_path = VIDEO_DIR / safe_name
    if not video_path.is_file():
        raise HTTPException(404, "Video not found")
    if market_type.casefold().strip() != "forex":
        raise HTTPException(400, "Only normal Forex lessons are enabled in this workflow.")
    from lesson_job_runner import process_lesson_resumable
    try:
        success, message, active_job_id = process_lesson_resumable(
            str(video_path), lesson_name, "forex", job_id.strip() or None
        )
        if not success:
            raise HTTPException(400, message)
        return {"status": "completed", "message": message, "job_id": active_job_id}
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(500, str(error))

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
