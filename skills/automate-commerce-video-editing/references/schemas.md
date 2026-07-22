# Data contracts

## Project layout

```text
project/
├── AGENTS.md
├── project.json
├── assets/
├── work/
│   └── <job>/
│       ├── source/
│       ├── shots/
│       ├── keyframes/
│       ├── audio/
│       ├── voice/
│       ├── material/fragmentNN/
│       ├── render_segments/
│       ├── recipe.json
│       ├── script.txt
│       ├── matches.json
│       ├── fragment_plan.json
│       ├── captions.srt
│       ├── remix.mp4
│       └── validation-report.json
└── final/
```

## `recipe.json`

Required top-level fields:

```json
{
  "schema_version": "1.0",
  "job_id": "uuid",
  "created_at": "ISO-8601",
  "updated_at": "ISO-8601",
  "reference": {
    "path": "source/reference.mp4",
    "duration": 12.34,
    "width": 1080,
    "height": 1920,
    "fps": 30.0
  },
  "target": {"width": 1080, "height": 1920, "fps": 30},
  "detection": {"method": "ffmpeg-scene", "threshold": 0.30, "min_shot": 0.35},
  "audio": {"reference_audio": "audio/reference.mp3", "final_voice": null},
  "script_path": "script.txt",
  "shots": []
}
```

Every shot contains `id`, `index`, `start`, `end`, `reference_duration`, `target_duration`, `keyframe`, `reference_clip`, `text`, and optional `voice`. Reference intervals must be ordered and non-overlapping. `target_duration` may differ after reviewed narration is generated.

## `matches.json`

Store up to five ranked candidates per shot. Each candidate contains `source`, `seek`, `category`, `score`, `selection_score`, and `chosen`. Scores are visual heuristics, not semantic guarantees.

## `fragment_plan.json`

Each fragment contains:

```json
{
  "shot_id": "shot-001",
  "status": "matched",
  "confidence": 0.82,
  "source": "/absolute/source/path.mp4",
  "copied_path": "material/fragment01/source.mp4",
  "seek": 1.2,
  "category": "product-demo",
  "target_duration": 2.4
}
```

Allowed statuses are `matched` and `missing`. Do not render `missing` fragments unless the user explicitly requests a diagnostic placeholder preview.

## Validation

Treat missing files, overlapping reference shots, invalid durations, wrong final resolution, and final duration drift above 0.25 seconds as errors. Treat low-confidence matches, empty narration, and absent Jianying outputs as warnings unless that stage was explicitly requested.
