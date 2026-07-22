---
name: automate-commerce-video-editing
description: Build repeatable ecommerce, advertising, product-demo, faceless-selling, or simple montage videos from a benchmark MP4/MOV and an owned material library. Use when Codex must detect shot boundaries, preserve a proven video's timing and camera grammar without copying identity-bearing content, visually match replacement clips, prepare reviewed narration, generate subtitles and a 9:16 preview, create an editable Jianying draft, or validate a batch video-editing project.
---

# Automate Commerce Video Editing

Turn one reference video plus an owned material library into a reviewable remix project. Preserve timing, shot order, and persuasive function; replace people, products, brands, packaging, captions, music, and watermarks.

## Required inputs

Locate or ask for:

- one reference `.mp4` or `.mov`;
- one directory of user-owned video/image materials;
- optional reviewed narration, Doubao credentials, target resolution, and Jianying draft root.

Default to Chinese, 1080×1920, 30 fps, the source duration, and a match threshold of `0.60`. Never select unrelated materials merely to fill a gap.

## Workflow

Resolve the directory containing this `SKILL.md` as `SKILL_DIR`; never assume a fixed username or home-directory path. Set the script path once:

```bash
VIDEO_FLOW="$SKILL_DIR/scripts/commerce_video.py"
```

### 1. Check the environment

```bash
python3 "$VIDEO_FLOW" env-check
```

Require FFmpeg and FFprobe for the core pipeline. Treat `pyJianYingDraft` and Jianying Pro as optional until draft generation. Prefer Python 3.8 or 3.11 for the draft dependency even when the core pipeline uses a newer Python.

### 2. Initialize the durable project

```bash
python3 "$VIDEO_FLOW" init-project --project /absolute/path/project --name "campaign-name"
```

This creates `assets/`, `work/`, `final/`, `project.json`, and `AGENTS.md`. Preserve an existing `AGENTS.md` unless the user explicitly requests replacement.

### 3. Analyze the reference

Create one job directory under `work/` and run:

```bash
python3 "$VIDEO_FLOW" analyze \
  --reference /absolute/path/reference.mp4 \
  --work-dir /absolute/path/project/work/2026-07-22-campaign
```

Inspect `recipe.json`, `keyframes/`, and `shots/`. Ask the user to confirm obviously uncertain cuts. Edit `script.txt` so each `shot-NNN<TAB>text` line contains the intended replacement copy. Never claim the generated blank transcript is ASR output.

### 4. Match replacement materials

```bash
python3 "$VIDEO_FLOW" match \
  --recipe /absolute/path/job/recipe.json \
  --assets /absolute/path/project/assets \
  --threshold 0.60
```

Review `fragment_plan.json` and `matches.json`. Stop before rendering when any required fragment is `missing`; report those shot IDs and request better material. Selected files are copied into the job and never moved from the source library.

### 5. Prepare optional narration

Read [references/providers.md](references/providers.md) before using Doubao or existing voice files. Review `script.txt` before sending text to any external TTS provider.

For a no-network timing rehearsal:

```bash
python3 "$VIDEO_FLOW" voice --recipe /absolute/path/job/recipe.json --provider silent
```

For Doubao, set credentials in environment variables and run `voice --provider doubao`. Never print secrets. Use `--dry-run` to validate the payload plan without transmitting text.

### 6. Render the preview and subtitles

```bash
python3 "$VIDEO_FLOW" render \
  --recipe /absolute/path/job/recipe.json \
  --plan /absolute/path/job/fragment_plan.json
```

Treat `remix.mp4` as a production preview, not a final creative edit. Keep missing-material placeholders disabled by default. Have the user check product accuracy, cut rhythm, captions, voice sync, and safe margins before publishing.

### 7. Generate an editable Jianying draft

Render first so every timeline segment has a stable, exact-duration local file. Then run:

```bash
python3 "$VIDEO_FLOW" draft \
  --recipe /absolute/path/job/recipe.json \
  --draft-root /absolute/path/JianyingPro-Drafts \
  --name "campaign-draft"
```

Use the current `pyJianYingDraft` API instead of hand-writing private draft IDs. Draft generation is supported on macOS, but automatic GUI export is not. Never overwrite an existing draft unless the user explicitly requests `--allow-replace`.

### 8. Validate and hand off

```bash
python3 "$VIDEO_FLOW" validate --recipe /absolute/path/job/recipe.json
```

Fix validation errors before delivery. Report the job directory, matched/total shots, missing shots, preview duration/resolution, narration provider, draft path, and whether the output is a preview or a manually reviewed final.

## Quality and rights gates

- Preserve structure and pacing, not a creator's identity or protected expression.
- Remove reference watermarks, logos, packaging, music, and unique slogans.
- Do not use personal files discovered elsewhere on disk; only use paths supplied or placed in the project.
- Keep a `0.60` default confidence floor and surface low-confidence shots.
- Avoid the same source in adjacent shots and three consecutive shots from one category when alternatives exist.
- Copy selected assets; never mutate or move the source library.
- Require human review before external TTS transmission, publication, ad spend, or final export.

## Data contracts

Read [references/schemas.md](references/schemas.md) when modifying the JSON files or extending the scripts. Read [references/providers.md](references/providers.md) for TTS and Jianying compatibility.
