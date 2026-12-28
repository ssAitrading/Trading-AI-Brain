# Experimental local vision-model benchmark

This prototype tests whether a small, offline vision-language model can describe
teacher chart frames without Gemini. It is deliberately **not wired into the
production signal-learning or approval path**. It does not listen to source
audio, and every result is an unverified hypothesis.

## Candidate runtime

The candidate is SmolVLM2-500M-Video-Instruct in GGUF format, served by a CPU
build of llama.cpp. The official llama.cpp multimodal guide lists this model
family and supports image inputs through `llama-server`'s OpenAI-compatible
`/v1/chat/completions` endpoint. Multimodal support is actively evolving, so
the exact binary/model pairing must be smoke-tested before use.

Download a current **Linux x86_64 CPU** llama.cpp release from the official
llama.cpp GitHub releases page. Do not compile it in Cloud Shell unless there
is sufficient disk space. Confirm the binary works:

```bash
./llama-server --version
```

Start the model server in one Cloud Shell terminal:

```bash
./llama-server \
  -hf ggml-org/SmolVLM2-500M-Video-Instruct-GGUF \
  --host 127.0.0.1 --port 8080 --ctx-size 8192 \
  --n-gpu-layers 0 --no-mmproj-offload
```

The first start downloads the model. Check disk space first with `df -h "$HOME"`.
Do not remove Whisper caches or existing lesson artifacts to make room. If the
model cannot be loaded within available RAM/disk, stop and keep Gemini as the
optional analysis provider rather than deleting valid project data.

## One-clip benchmark

In a second terminal, from the repository root:

```bash
python -m unittest tests.test_local_vlm_strategy_teacher -v
python local_vlm_strategy_teacher.py \
  "/path/to/strategy_clip.mp4" \
  "/path/to/clip_manifest.json" \
  --output "/path/to/local_vlm_dossier.json" \
  --server http://127.0.0.1:8080/v1 --max-frames 6
```

The analyzer selects up to six timestamped frames evenly across the clip and
passes them with the preserved ASR transcript to the local model. It validates
the Live Binary Options / OTC-disabled scope and evidence timestamps, then saves
a hypothesis with `human_verified=false` and
`approved_for_signal_engine=false`.

## Acceptance gate before production integration

Compare the dossier against the original teacher video, original audio, and
the manually verified review pack. Record, for every claim, whether its
direction, candle sequence, support/resistance interpretation, entry timing,
expiry, invalidation, and no-trade conditions are actually supported. Count
unsupported claims as errors, not as partial credit.

Do not integrate this model into the automatic learning stage unless it
reliably recovers the already verified evidence and does not invent trade rules.
A small model may be useful for chart descriptions but fail at multi-step
candlestick reasoning. If it fails the acceptance set, keep it as a visual
captioning aid only and do not promote it to strategy understanding.

Even if it passes this first benchmark, it remains a hypothesis generator.
Human review and all existing live-market, provider, strategy-approval, and
NO_SIGNAL gates remain mandatory. This benchmark makes no profitability claim.


## Optional pipeline integration (after acceptance only)

The repository now has an opt-in provider switch:

```bash
export TRADING_AI_TEACHER_PROVIDER=local_llama_cpp
export TRADING_AI_LOCAL_VLM_URL=http://127.0.0.1:8080/v1
export TRADING_AI_LOCAL_VLM_MODEL=ggml-org/SmolVLM2-500M-Video-Instruct-GGUF:Q8_0
```

With these variables set before starting the lesson upload service, its
strategy-learning stage uses local clip analysis and local episode synthesis.
The current resumable pipeline defaults to the local provider. Treat this as an experimental hypothesis path only; do not promote its output to verified strategy knowledge or signal approval until the real-media benchmark above passes. The small model's
structured reasoning may fail validation or miss chart semantics; the pipeline
must stop rather than silently use incomplete dossiers. The existing human
review, independent held-out assessment, and signal-engine approval gates
remain unchanged.
