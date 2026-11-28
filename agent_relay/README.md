---
title: NAMMA assistant relay
emoji: 🗣️
colorFrom: red
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
---

Keeps the Gemini and ElevenLabs keys on the server for the NAMMA tour assistant (chat, voice, object marking).
Set `GEMINI_API_KEY` and `ELEVENLABS_API_KEY` as Space secrets. Only NAMMA tour pages (`*.static.hf.space`) may call it.
Endpoints: `POST /chat`, `POST /tts`, `POST /stt`, `GET /health`. Source: `agent_relay/` in the NAMMA repo.
