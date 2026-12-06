# movie-as-code

[![CI](https://github.com/ezragoodluck/movie-as-code/actions/workflows/ci.yml/badge.svg)](https://github.com/ezragoodluck/movie-as-code/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)

**Declarative AI short-film production pipeline** built around **hard visual QA gates**, **pluggable xAI Grok Imagine & ComfyUI generation adapters**, and **zero-cost local FFmpeg assembly**.

Instead of clicking through web UIs and burning GPU/API credits on drifting characters or frozen video tails, `movie-as-code` treats a 30-second animated short film like a versioned build artifact.

```mermaid
flowchart LR
  SB["storyboard.json\n(Style Bible + Shots + Audio)"] --> VAL["1. Schema & Continuity\nValidator"]
  VAL --> KF["2. Keyframe Generation\n(Grok Imagine 2.0 / ComfyUI)"]
  KF --> CS["3. 3x2 Contact Sheet\n+ 5-Question Hard QA Gate"]
  CS -- "BLOCKED if failed" --> KF
  CS -- "PASSED" --> VID["4. Async Video Render\n(Grok Imagine Video 1.5 / I2V)"]
  SB --> AUD["ACE-Step 1.5 Audio Graph\n(MIT Open-Source BGM/Vocal)"]
  VID --> QA4["5. 4-Point Strip QA\n(0%/33%/66%/100% Tail Freeze)"]
  QA4 --> STITCH["6. Local FFmpeg Assembly\n(fadeblack · loudnorm · SRT)"]
  AUD --> STITCH
```

---

## Why Movie-as-Code?

When producing serialized 30-second AI short films, three failure modes waste most compute:
1. **Character & wardrobe drift across cuts** — solved by declarative `style_bible` anchors, explicit `continuity_ref` links, and pixel-locked `end_frame_prompt` transitions.
2. **Burning video credits on flawed keyframes** — solved by a **0-VLM Contact-Sheet Hard Gate** (`contact_sheet_review.json`) that blocks video rendering unless all 5 visual continuity checks pass.
3. **Silent tail-frame freezes in generated clips** — solved by automated `0% / 33% / 66% / 100%` frame sampling and pixel-diff tail-freeze detection before final FFmpeg assembly.

---

## Backends Supported

| Backend | Role | Endpoints / Graphs |
| :--- | :--- | :--- |
| **xAI Grok Imagine** (`engines/grok_imagine.py`) | Keyframe T2I, continuity I2I edits, async I2V with native audio/speech sync | `POST /v1/images/generations` (`grok-imagine-image-2.0`), `POST /v1/images/edits`, `POST /v1/videos/generations` (`grok-imagine-video-1.5`) + `GET /v1/videos/{request_id}` |
| **ComfyUI** (`engines/comfyui.py`) | Local or SSH-tunneled GPU rendering + MIT commercial-clean music/vocals | **ACE-Step 1.5 Turbo AIO** (`TextEncodeAceStepAudio1.5` + `KSampler` + `VAEDecodeAudio`) & I2V execution plans |
| **Local FFmpeg** (`stitch.py`) | Deterministic `0-CU` assembly | Aspect-ratio scaling/cropping, `fadeblack` transitions, `-14.5 LUFS` `loudnorm`, BGM gain ducking, SRT subtitle burn-in |

---

## Quickstart

```bash
# 1. Install editable with imaging & test extras
pip install -e ".[dev]"

# 2. Validate the bundled 30-second example storyboard
movie-as-code validate examples/rainy_station_30s/storyboard.json

# 3. Preview deterministic xAI Grok Imagine keyframe + video render plan (no API key required for --dry-run)
movie-as-code render examples/rainy_station_30s/storyboard.json --engine grok --dry-run

# 4. Generate a ComfyUI ACE-Step 1.5 Turbo audio workflow graph
movie-as-code audio-graph examples/rainy_station_30s/storyboard.json

# 5. Enforce the 5-question keyframe QA gate before live rendering
movie-as-code approve-gate outputs/rainy_station_30s/contact_sheet_review.json --reviewer human --notes "All 6 keyframes verified"

# 6. Preview the deterministic local FFmpeg assembly command
movie-as-code stitch examples/rainy_station_30s/storyboard.json --clips-dir outputs/rainy_station_30s/clips --dry-run
```

### Live xAI Grok Imagine Usage

Set your key strictly via environment variable (never committed to storyboard files):

```bash
export XAI_API_KEY="<YOUR_XAI_API_KEY>"
```

```python
from movie_as_code.engines.grok_imagine import GrokImagineClient

client = GrokImagineClient()
job = client.submit_video(
    "2.5D hand-painted anime cinema, warm rain reflections at a dusk train platform",
    duration=5,
    aspect_ratio="9:16",
)
result = client.poll_video(job["request_id"])
print(result["video"]["url"])
```

---

## Running Tests

```bash
pytest -v
```

---

## Roadmap (Building with Grok)

- [ ] End-to-end live Grok Imagine 2.0 Start+End frame derivation (`POST /v1/images/edits`) + Grok Imagine Video 1.5 batch executor with bounded rate-limiting
- [ ] Grok Voice / narration timing alignment against `storyboard.json` subtitle cues
- [ ] Automated A/B take comparison strips (`0% / 33% / 66% / 100%`) directly inside CLI review mode
- [ ] ROCm / MI300X multi-shot batch worker profile for high-VRAM open-source video models

---

## License

MIT — see [LICENSE](./LICENSE).
