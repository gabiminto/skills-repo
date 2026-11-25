---
name: gemini-api
description: Use the Google Gemini API CLI (`gemini-api`) to generate or edit images, speech, music, and video, analyze PDFs/media/YouTube URLs, transcribe audio/video, or launch background Gemini managed agents such as Deep Research.
---

# Gemini API CLI (`gemini-api`)

Use `gemini-api` through the shell whenever a task needs generated media assets (hero images, illustrations, voiceovers, music, video), multimodal file analysis, audio/video transcription, or a background Gemini managed agent.

## Discovery & Safety Rules

1. Inspect flags and request schemas directly from the binary before guessing:
   - `gemini-api --help` or `gemini-api --usage` (complete machine-readable command tree)
   - `gemini-api <command> --schema` (JSON Schema for `--body` payloads)
2. Preview calls offline before spending quota:
   - `gemini-api <command> ... --dry-run` (or `--dry-run --output-format json`)
3. For discrete JSON output or `--jq` filtering on streaming commands (`generate`, `agent run`, `agent status --stream`), pass `--stream=false --output-format json`.
4. Capture returned file paths (from media commands) and interaction IDs (from `generate` / `agent run`) for downstream steps.
5. Check auth with `gemini-api whoami`. If unconfigured, ask the user to set `GEMINI_API_KEY` or run `gemini-api configure --interactive`.

## Common Workflows

```bash
# Generate or edit an image (default: gemini-nano-banana-2.1)
gemini-api image "Minimal architectural illustration of a coastal studio" --out ./assets/hero.jpg
gemini-api image "Adjust lighting to golden hour" -i ./assets/hero.jpg --out ./assets/hero-warm.jpg

# Text-to-speech, music, and video
gemini-api tts "Welcome to the demo." --out ./assets/welcome.wav
gemini-api music "Warm ambient synth for a product walkthrough" --out ./assets/
gemini-api video "Slow pan across a sunlit desk" --out ./assets/

# Analyze PDFs, images, audio, video, or YouTube URLs
gemini-api analyze --input brief.pdf "Summarize the technical constraints"
gemini-api transcribe --input recording.mp4 --format md --out transcript.md

# Background managed agent (e.g. Deep Research)
INTERACTION_ID=$(gemini-api agent run "Research X with sources" \
  --agent deep-research-preview-04-2026 --background --jq '.id')
gemini-api agent status "$INTERACTION_ID" --stream=false --output-format json
```
