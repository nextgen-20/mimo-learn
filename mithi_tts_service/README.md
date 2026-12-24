---
title: Mimo Mithi V2 Flash TTS
emoji: 🎙️
colorFrom: purple
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
license: apache-2.0
---

# Mimo Mithi V2 Flash Cloud TTS Service

Standalone CPU inference API for [`Oomni/mithi-v2-flash`](https://huggingface.co/Oomni/mithi-v2-flash) (Apache-2.0).

## Why Hugging Face Spaces (Free CPU Basic)
- **Zero local dependencies:** PyTorch, Transformers, SpaCy, and model weights run on the Space container, not on the student's or developer's laptop.
- **Cost:** Free on Hugging Face Spaces CPU Basic (2 vCPU, 16 GB RAM).
- **Free-tier limitations:** Spaces sleep after inactivity (cold start ~20–40s on the first request), CPU synthesis takes a few seconds per chunk, and free uptime is subject to Hugging Face capacity.

## Deployment Steps
1. Create a new Space on Hugging Face (`sdk: docker`, `CPU basic` free tier).
2. Upload the contents of `mithi_tts_service/` (`Dockerfile`, `requirements.txt`, `app.py`, `README.md`) to the Space.
3. Optional security: add a Space Secret named `MITHI_SERVICE_TOKEN` with a random secret string.
4. Set in Mimo's backend `.env`:
   - `MIMO_MITHI_TTS_URL=https://<your-hf-username>-<your-space-name>.hf.space/synthesize`
   - `MIMO_MITHI_TTS_TOKEN=<same secret if set>`
