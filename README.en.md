<h1 align="center"><img src="docs/assets/brand-lockup.svg" alt="AI Novel Studio Workflow Core" width="620"></h1>

<p align="center"><strong>Turn a novel into a reviewable audiovisual story.</strong><br>TXT → Story Bible → Storyboard → Image / Video → Voice → Final edit</p>

<p align="center"><a href="README.md">简体中文</a> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a> · <a href="README.zh-TW.md">繁體中文</a></p>

<p align="center"><a href="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/stargazers"><img src="https://img.shields.io/github/stars/TuqicZ/AI_Novel_Studio_Workflow_Core?style=social" alt="GitHub stars"></a> <a href="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/actions/workflows/offline-tests.yml"><img src="https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core/actions/workflows/offline-tests.yml/badge.svg?branch=main" alt="Offline regression tests"></a></p>

<p align="center"><a href="#quick-start">Quick start</a> · <a href="#demo-media">Demo media</a> · <a href="使用手册.md">Setup manual</a> · <a href="tests/README.md">Testing</a> · <a href="CONTRIBUTING.md">Contributing</a></p>

A locally orchestrated workflow that turns TXT novels into chapter records, a Story Bible, episode scripts, shot lists and, with the required media tools, narrated MP4 videos. Text indexing does not require a GPU. Existing media configurations primarily target Windows and AMD/ROCm; actual compatibility depends on your hardware and inference environment.

![Novel indexing, direction and media production workflow](docs/assets/workflow.svg)

## Demo Media

The panels below reserve space for text-to-image, image-to-video, voice/editing and an end-to-end walkthrough. **No synthetic results are shown here.** Replace the slots only after recording a real run on the target setup.

![Reserved slots for genuine image, video, voice and end-to-end project captures](docs/assets/demo-slots.svg)

When publishing a demo, record the prompt, model/provider, resolution, GPU and runtime. Confirm text rights and provider data handling before sharing novel excerpts or online TTS output.

> **Local orchestration is not the same as fully offline operation.** MiniMax and edge-tts both require network access. Initial model downloads also require network access. For offline text indexing, set `ollama.enabled=false` in `config/settings.json` before running. Offline regression tests use fake providers, not real model inference.

Detailed setup and testing guides are currently in Simplified Chinese; see the linked manuals for full configuration and troubleshooting.

## Capabilities

- Decode UTF-8, GB18030 and BIG5 text and split chapters using rules primarily designed for Chinese novels.
- Extract characters, events and unresolved clues with local rules; optionally enhance summaries with Ollama.
- Export a Story Bible and episode JSON for inspection and reuse. Episode JSON carries `schema_version`; legacy files are normalized on read and newer versions are rejected. Consistency still requires editorial review.
- Produce shot descriptions, prompts, dialogue, speakers, emotions and durations through a director stage.
- Generate SDXL frames and optional SVD clips using a separately configured inference interpreter.
- Synthesize speech with MiniMax, falling back to the online edge-tts service; persist a per-book voice mapping that supports manual overrides and the CLI `--voice-override SPEAKER=PROVIDER:VOICE` flag.
- Compose video and subtitles with FFmpeg, through CLI scripts or the FastAPI web interface.
- Validate storyboards before generation and report structured stage outcomes; choose a allow-fallback or strict policy.

See the [video contract guide (Simplified Chinese)](docs/video.md) for generator protocols, validation and degradation details, the [web structure guide (Simplified Chinese)](docs/web.md) for static assets, routers and lifecycle injection, and the [settings guide (Simplified Chinese)](docs/settings.md) for configuration loading and validation.

Translated documentation does not imply a translated interface or support for every novel language. Validate non-Chinese chapter formats before relying on the parser.

## Choose Your Setup

| Goal | Requirements |
| --- | --- |
| Text indexing | Python 3.11+, application dependencies; Ollama is optional |
| Offline regression tests | Development dependencies; no GPU, models or FFmpeg required |
| Video production | FFmpeg, separately prepared model/runtime environment, optional online speech services |

The existing SDXL/SVD integration uses a ComfyUI portable environment's `python_embeded`. Verify torch, ROCm/CUDA, diffusers and driver compatibility yourself. A portable package name is not a compatibility guarantee. Configure the interpreter and model paths for your machine rather than reusing example Windows paths.

## Quick Start

Run from the repository root. This refactoring work is currently on the development branch:

```bash
git clone https://github.com/TuqicZ/AI_Novel_Studio_Workflow_Core.git
cd AI_Novel_Studio_Workflow_Core
git switch ft_20260221_devlop_branch
```

### Windows

```powershell
.\install\01_install_windows.bat
.\start_windows.bat
```

Open `http://127.0.0.1:8000`. The installer creates `.venv`, installs application dependencies and initializes SQLite. It does not install all GPU models or drivers.

To use the CLI instead:

```powershell
.\.venv\Scripts\python.exe run_workflow.py --input novels/input/demo_novel.txt --episodes 2
.\.venv\Scripts\python.exe run_video.py --episode episodes/book_1_EP001.json
# Append --regenerate to ignore cached manifest stages and rebuild everything
```

Use the episode path actually returned by indexing; `book_1_EP001.json` is an example. The indexer also accepts `--book-name` and `--author`.

### Linux: Text Indexing and Development

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_workflow.py --input novels/input/demo_novel.txt --episodes 2
.venv/bin/python -m uvicorn backend.web.app:app --host 127.0.0.1 --port 8000
```

Disable `ollama.enabled` before indexing if Ollama is not being used. Starting the web server is optional for CLI-only use. This text workflow does not validate Linux GPU video production or make the example Windows model paths portable.

## Configuration

Edit `config/settings.json` before running. Keep real credentials out of version control.

| Key | Purpose |
| --- | --- |
| `ollama.enabled / model` | Enable local Ollama summaries and select the model |
| `workflow.episode_chapters` | Chapters per episode |
| `tasks.max_workers` | Execution threads per project process, 1–8; default 1 |
| `tasks.max_queued` | Additional admission slots, 0–128; default 16 |
| `tasks.history_limit` | Finished task records kept on startup, 0–100000; default 500, 0 disables pruning |
| `video.resolution / fps` | Output dimensions and frame rate |
| `video.policy` | `degrade` (allow fallbacks) or `strict` (fail on any degraded stage) |
| `video.subtitle` | Enable subtitle rendering |
| `svd.python_path` | Interpreter containing the GPU inference dependencies |
| `svd.model_path` | SVD model directory; normally `models/svd` |
| `sdxl.checkpoint` | SDXL checkpoint location |
| `tts.provider` | Primary speech provider: `minimax` or `edge` |
| `tts.fallback` | Fallback order as a comma-separated string or list; defaults to `edge`, `null` disables fallback |
| `tts.voice_pool / emotion_speed` | Voice pool (per-book mapping takes priority) and emotion-dependent speed |
| `tts.minimax.api_key / group_id` | Online MiniMax credentials |
| `ffmpeg.binary` | FFmpeg executable name or path |

The `tts.fallback` setting controls the provider fallback chain, so speech can try providers in the configured order. An unavailable model may result in placeholder or static imagery. Failed speech may result in no audio. FFmpeg is still required for composition, and a degraded output is not proof of successful full animation generation.

## Outputs and Source Layout

| Location | Contents |
| --- | --- |
| `database/studio.db` | Runtime SQLite records |
| `database/tasks.db` | Durable task inputs, state, timestamps and results |
| `story_bible/book_<id>.json` | Story Bible |
| `episodes/book_<id>_EP<no>.json` | Episode scripts |
| `output/book_<id>/EP<no>/script.json` | Shot list |
| `output/book_<id>/EP<no>/frames/` | Images |
| `output/book_<id>/EP<no>/clips/` | Video clips |
| `output/book_<id>/EP<no>/audio/` | Speech files |
| `output/book_<id>/EP<no>/EP<no>.mp4` | Composed video |

`backend/workflow/` handles indexing, `backend/video/` handles media orchestration, `backend/web/app.py` provides the web interface, and `database/` contains the SQLite helpers and schema. Model weights and generated media are not bundled.

## Tests and Troubleshooting

In an activated virtual environment:

```bash
python -m pip install -r requirements-dev.txt
python tests/run_offline.py
```

Dependency installation requires a package source or a prepared offline cache. Test execution blocks network connections and external processes. CI covers Ubuntu/Windows and Python 3.11/3.12; consult the latest Actions results rather than assuming every platform passed. Real model scripts must be run explicitly with their documented prerequisites.

- Missing Ollama: disable it for rule-based indexing, or prepare the configured model and service.
- Missing images/clips: check the inference interpreter, model paths and GPU availability first.
- Missing audio: check network access, MiniMax credentials and edge-tts availability.
- Composition failure: verify FFmpeg is available in the application environment.

## Known Limits and Contribution

Web task history is persisted in `database/tasks.db` and can be queried through `/api/tasks?limit=20` or the task ID; `/api/tasks/summary` reports state counts and capacity. The page history panel lists recent tasks and can cancel queued tasks or delete finished ones; the same operations are available through `POST /api/task/{id}/cancel` and `DELETE /api/task/{id}`, and startup keeps only the newest `tasks.history_limit` terminal records. Startup marks abandoned queued/running records as `interrupted` rather than replaying them. Old in-memory task history cannot be migrated. The API retains legacy `status=done/error` responses and adds the canonical `state` field.

Run one web process per project, with bounded execution threads and admission capacity. A full queue returns 429; a duplicate active episode returns 409. A second process cannot take over the same task database. See the [task operations guide (Simplified Chinese)](docs/tasks.md) for configuration and recovery details.

Episode protection is enforced by an episode lock for both the web executor and direct CLI runs. Re-running an episode keeps intermediate directories by default, reuses completed stages whose input fingerprint is unchanged via `manifest.json`, and atomically replaces the final video only after composition succeeds; `regenerate=True` is required to clear cached work. Voice assignments are persisted per book in `config/voices_book_<id>.json`; invalid overrides or missing provider voices degrade visibly through `voice_warnings`. The web interface has no user authentication: bind it to a trusted local address, not the public internet. Uploaded inputs have no automatic retention policy and must be managed locally.

Read the [contribution guide](CONTRIBUTING.md), discuss scope in an existing Issue, and attach reproducible validation results. Do not upload private novel text, credentials, model weights or generated media. Respect the rights and licenses of source texts and models; publication of a repository is not a substitute for an explicit project license.