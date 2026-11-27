import os
import uuid
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
import uvicorn

app = FastAPI()

CHUNK_DIR = Path("upload_chunks")
VIDEO_DIR = Path("uploaded_videos")

CHUNK_DIR.mkdir(exist_ok=True)
VIDEO_DIR.mkdir(exist_ok=True)


PAGE = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>Trading AI Brain</title>
    <style>
        body {
            font-family: Arial;
            max-width: 700px;
            margin: 50px auto;
            padding: 20px;
        }
        button { padding: 12px 20px; cursor: pointer; }
        progress { width: 100%; height: 25px; }
    </style>
</head>
<body>
    <h1>🧠 Trading AI Brain</h1>
    <h2>Teacher Lesson Video Upload</h2>

    <label>Lesson Name</label><br><br>
    <input id="lesson" value="Trading Lesson"
           style="width:100%;padding:10px"><br><br>

    <input type="file" id="video"
           accept=".mp4,.mov,.avi,.mkv"><br><br>

    <button onclick="uploadVideo()">Upload Video</button>

    <p id="status">Choose a video to begin.</p>
    <progress id="progress" value="0" max="100"></progress>

    <br><br>
    <button id="process" onclick="processVideo()" disabled>
        Process Lesson Video
    </button>

    <script>
    let uploadedFilename = "";

    async function uploadVideo() {
        const file = document.getElementById("video").files[0];
        const status = document.getElementById("status");
        const progress = document.getElementById("progress");

        if (!file) {
            status.textContent = "Please choose a video first.";
            return;
        }

        const uploadId = crypto.randomUUID();
        const chunkSize = 1024 * 1024;
        const totalChunks = Math.ceil(file.size / chunkSize);

        document.getElementById("process").disabled = true;
        status.textContent = "Uploading video...";

        try {
            for (let i = 0; i < totalChunks; i++) {
                const chunk = file.slice(
                    i * chunkSize,
                    Math.min((i + 1) * chunkSize, file.size)
                );

                const url = `/upload/${uploadId}/${i}?filename=${
                    encodeURIComponent(file.name)
                }`;

                const response = await fetch(url, {
                    method: "POST",
                    body: chunk
                });

                if (!response.ok) {
                    throw new Error(await response.text());
                }

                progress.value = ((i + 1) / totalChunks) * 100;
                status.textContent =
                    `Uploading: ${i + 1} / ${totalChunks} parts`;
            }

            const finish = await fetch(
                `/finish/${uploadId}?filename=${
                    encodeURIComponent(file.name)
                }&total_chunks=${totalChunks}`,
                { method: "POST" }
            );

            if (!finish.ok) throw new Error(await finish.text());

            const result = await finish.json();
            uploadedFilename = result.filename;

            status.textContent = "Video uploaded successfully!";
            document.getElementById("process").disabled = false;

        } catch (error) {
            status.textContent = "Upload error: " + error.message;
        }
    }

    async function processVideo() {
        const lesson = document.getElementById("lesson").value;

        const url = `/process?filename=${
            encodeURIComponent(uploadedFilename)
        }&lesson_name=${encodeURIComponent(lesson)}`;

        document.getElementById("process").disabled = true;
        document.getElementById("status").textContent =
            "Processing lesson. Please wait...";

        try {
            const response = await fetch(url, { method: "POST" });
            const result = await response.json();

            if (!response.ok) throw new Error(result.detail || "Processing failed");

            document.getElementById("status").textContent =
                "Lesson processing completed!";
        } catch (error) {
            document.getElementById("status").textContent =
                "Processing error: " + error.message;
        }
    }
    </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def home():
    return PAGE


@app.post("/upload/{upload_id}/{chunk_index}")
async def receive_chunk(
    upload_id: str,
    chunk_index: int,
    request: Request,
    filename: str
):
    if chunk_index < 0 or len(upload_id) > 100:
        raise HTTPException(400, "Invalid upload details")

    data = await request.body()

    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(413, "Chunk is too large")

    folder = CHUNK_DIR / upload_id
    folder.mkdir(exist_ok=True)

    chunk_path = folder / str(chunk_index)
    chunk_path.write_bytes(data)

    return {"received": chunk_index}


@app.post("/finish/{upload_id}")
async def finish_upload(
    upload_id: str,
    filename: str,
    total_chunks: int
):
    folder = CHUNK_DIR / upload_id
    safe_name = os.path.basename(filename)

    if not folder.is_dir() or total_chunks < 1:
        raise HTTPException(400, "Upload not found")

    final_path = VIDEO_DIR / safe_name

    with open(final_path, "wb") as output:
        for index in range(total_chunks):
            chunk_path = folder / str(index)

            if not chunk_path.exists():
                raise HTTPException(400, f"Missing part {index}")

            output.write(chunk_path.read_bytes())

    for item in folder.iterdir():
        item.unlink()
    folder.rmdir()

    return {"filename": safe_name}


@app.post("/process")
async def process_video(filename: str, lesson_name: str):
    safe_name = os.path.basename(filename)
    video_path = VIDEO_DIR / safe_name

    if not video_path.is_file():
        raise HTTPException(404, "Video not found")

    from lesson_processor import process_lesson

    try:
        success, message = process_lesson(str(video_path), lesson_name)
        if not success:
            raise HTTPException(400, message)
        return {"status": "completed", "message": message}
    except Exception as error:
        raise HTTPException(500, str(error))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)