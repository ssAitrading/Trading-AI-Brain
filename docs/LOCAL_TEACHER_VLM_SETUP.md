# Local teacher strategy analysis (Gemini-free)

The resumable teacher-learning pipeline now defaults to the local `llama.cpp`
vision-language provider. Gemini is opt-in only via
`TRADING_AI_TEACHER_PROVIDER=gemini`.

## Model and server

Use the small Apache-2.0 SmolVLM2 video-instruct GGUF model. The project adapter
sends timestamped chart frames plus the preserved transcript to an OpenAI-
compatible local server. It does not send the original audio to the VLM; the
original recording must still be checked by a human. The model output is only a
hypothesis and is never approved for signal generation automatically.

Install the prebuilt llama.cpp app (no source compilation):

```bash
curl -LsSf https://llama.app/install.sh | sh
```

Start the model server and keep this terminal/session running:

```bash
llama serve -hf ggml-org/SmolVLM2-500M-Video-Instruct-GGUF:Q8_0 \
  --host 127.0.0.1 --port 8080 \
  -c 8192 -t 2 -np 1 -ngl 0
```

The Q8_0 model weights are listed at approximately 437 MB; the multimodal
projector is downloaded by llama.cpp as part of the model. CPU-only inference
is selected with `-ngl 0`. The default adapter URL is
`http://127.0.0.1:8080/v1` and the expected API model name is
`ggml-org/SmolVLM2-500M-Video-Instruct-GGUF:Q8_0`.

In a second Cloud Shell terminal, verify the server:

```bash
curl -fsS http://127.0.0.1:8080/v1/models
```

The response must list `ggml-org/SmolVLM2-500M-Video-Instruct-GGUF:Q8_0` (unless you explicitly configured a server alias). If the Cloud Shell session is restarted,
start the server again before resuming the lesson.

## Resume the existing lesson

No Gemini API key is needed for teacher-clip analysis or episode synthesis.
The provider default is already `local_llama_cpp`; it can also be made explicit:

```bash
export TRADING_AI_TEACHER_PROVIDER=local_llama_cpp
export TRADING_AI_LOCAL_VLM_URL=http://127.0.0.1:8080/v1
export TRADING_AI_LOCAL_VLM_MODEL=ggml-org/SmolVLM2-500M-Video-Instruct-GGUF:Q8_0
```

Then resume the existing lesson with its original video and Job ID. Do not create
a new job, delete SQLite rows, clear checkpoints, or re-run completed
transcription/translation stages. The local VLM has its own analysis checkpoint
namespace, so prior Gemini cooldown records are not used.

## Evidence and safety limits

- Existing original transcripts and English translation sidecars are preserved;
  current translation hashes are reused without retranslating.
- Local analysis uses up to six timestamped chart frames per clip and the
  preserved transcript. It does not listen to the original audio.
- Dossiers and episode syntheses remain `needs_human_review=true`,
  `human_verified=false`, and `approved_for_signal_engine=false`.
- Human review must compare the saved claims against original audio, full video,
  transcript/translation, and chart frames.
- This path is a quota-free local fallback, not a claim that a 500M model has
  the same semantic accuracy as a larger multimodal model. If the output is
  weak or incomplete, retain the uncertainty and do not approve it as a rule.
