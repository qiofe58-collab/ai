# Provider and compatibility notes

## Doubao TTS

The optional adapter uses the current Volcengine asynchronous TTS endpoints:

- submit: `https://openspeech.bytedance.com/api/v1/tts_async/submit`
- query: `https://openspeech.bytedance.com/api/v1/tts_async/query`

Set these environment variables without committing them:

```bash
export DOUBAO_APP_ID="..."
export DOUBAO_ACCESS_TOKEN="..."
export DOUBAO_RESOURCE_ID="..."
export DOUBAO_VOICE_TYPE="..."
```

Authentication uses `Authorization: Bearer;{token}` plus `Resource-Id`. The resource ID and voice type depend on the service purchased in the user's Volcengine console. Use `voice --dry-run` first. The async API can take minutes; do not use it when immediate response is required. The returned audio URL expires, so the script downloads it immediately.

Official references:

- https://www.volcengine.com/docs/6561/1096680
- https://www.volcengine.com/docs/6561/2228192

Sending reviewed copy to TTS transmits that text to Volcengine. Confirm the user intends that transmission when it was not already explicit.

## Existing voice files

Use `voice --provider files --audio-dir /path` with files named `shot-001.mp3`, `shot-002.wav`, and so on. The script normalizes them to 24 kHz mono WAV, measures actual duration, updates `recipe.json`, and creates `voice/final_voice.mp3`.

## Jianying drafts

Install the optional dependency in a compatible environment:

```bash
python3.11 -m venv .venv-jianying
.venv-jianying/bin/pip install pyJianYingDraft
```

The upstream project recommends Python 3.8 or 3.11. It supports draft generation on macOS/Linux, but GUI-controlled automatic export is Windows-only and generally limited to older Jianying versions. Current draft creation supports newer Jianying versions; loading encrypted templates can require an additional loader.

Project reference: https://github.com/GuanYixuan/pyJianYingDraft

Generate new drafts through the library so material IDs remain unique. Do not hand-edit or reuse IDs from an existing draft. Keep every referenced media path inside the project/job so the draft remains valid.
