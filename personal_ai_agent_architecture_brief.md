# Personal AI Assistant & Agent Stack — Project Brief

## 1. What We Want to Build
We are building a **100% self-hosted, local-first personal AI assistant and thinking partner** running in Docker. Rather than a generic ChatGPT-style text box, this system separates a **shared local intelligence and memory core** from **swappable user interfaces**:

* **Shared Brain & Memory:** Local LLM reasoning and tool execution grounded directly in your **Obsidian Markdown Vault**.
* **Interactive Full-Duplex Voice:** A live conversational voice interface where you can think out loud with the agent, interrupt it mid-sentence ("barge-in"), and hear it reason through problems while reading or updating your notes.
* **Swappable Workspaces & Mobile Access:** Action-oriented workspaces (bot rosters, live tool-execution cards, hot-swappable plugins) alongside native mobile companion apps and Telegram/WhatsApp bridges so you can switch seamlessly between voice, phone, and desktop.

---

## 2. Why We Are Building It This Way

### Complete Privacy & Zero Forced Cloud Accounts
Every component runs on your own hardware without mandatory external accounts, license registrations, or background telemetry. Your Obsidian notes, voice streams, and automations stay strictly on your local network (and optionally your private Tailscale mesh).

### Freedom from Rigid Interfaces ("Headless Core, Swappable Heads")
Different moments call for different interfaces—hands-free voice brainstorming while pacing, quick note capture from Telegram or a mobile app while away from your desk, or a plugin-driven agent dashboard at your workstation. Decoupling the backend from the UIs ensures you are never locked into a single frontend.

### Tailored to Your Exact Hardware Budget
Your machine (**Intel i3-12100, NVIDIA RTX 2080 Super with 8 GB VRAM, and 32 GB System RAM**) has an ideal balance for local AI if VRAM is budgeted carefully:
* **GPU VRAM (8.0 GB ceiling):** Reserved strictly for neural inference—running an 8B quantized reasoning model (~5.2 GB VRAM) alongside streaming Speech-to-Text and Text-to-Speech (~1.4 GB VRAM), leaving ~1.4 GB of safe VRAM headroom.
* **System RAM (32.0 GB ceiling) & CPU:** Absorbs all orchestration, WebRTC audio routing, webhook workflows, and web workspaces (~2.5 GB to 4 GB RAM, 0 GB VRAM).

---

## 3. Key Architectural Decisions & Trade-Offs

| Layer | Decision Made | Why We Chose It (and What We Ruled Out) |
| :--- | :--- | :--- |
| **LLM Engine** | **Ollama** running `hermes3:8b` (4-bit quantized) + `nomic-embed-text` | Tuned specifically for structured tool-calling, skills, and agentic reasoning inside ~5.2 GB VRAM. Avoids VRAM spillover into system RAM that slows down 14B+ models. |
| **Voice Pipeline** | **Pipecat (WebRTC + Silero VAD)** + **Speaches** (`faster-whisper-small` + `Kokoro-82M` TTS) | Delivers sub-second streaming voice and instant mid-sentence interruption within ~1.4 GB VRAM. **Ruled out:** basic walkie-talkie STT (too clunky) and monolithic end-to-end speech models like Moshi (require 12–16 GB+ VRAM and sacrifice tool-calling accuracy). |
| **Knowledge Base** | **Obsidian Vault** (Direct Docker bind-mount at `/vault`) | Plain local Markdown files shared across all containers—no proprietary database lock-in, and every note created by an agent appears instantly in Obsidian. |
| **Automation & Tool Bus** | **n8n** in **Strict Offline Isolation Mode** | Gives you fine-grained webhook and workflow control you can grow into gradually, with all cloud diagnostics, templates, and account prompts stripped out via environment flags. |
| **Workspace & Mobile Heads** | **Hermes Agent** + **DeepSeek Harness (DSH)** (via Docker Compose profiles) | **Hermes Agent** provides a Grok-inspired bot roster UI, built-in Telegram/WhatsApp bridges, and native mobile apps (*Herald* on Android, *Hermex* on iOS). **DSH** provides a Cordis-based "everything is a plugin" workspace. **Ruled out:** OpenClaw (excluded by preference) and Open WebUI (too generic). |

---

## 4. How We Should Build It

### A. Layered Docker Compose Topology
A single, clean `docker-compose.yml` defines the shared internal network (`agent_net`), persistent volumes, GPU reservations, and toggleable `profiles` (`hermes`, `dsh`, `voice`, `automation`) so individual heads can be started or stopped cleanly without affecting the core engine.

### B. Modular, Per-Service Setup Scripts (No Monolithic Mega-Script)
Instead of a single massive bootstrap script that hides what is happening, **each service gets its own small, self-contained setup/init script** inside `scripts/`. Each script handles only that service's configuration, directories, or model downloads and can be re-run safely on its own:

1. **`scripts/setup-ollama.sh`**
   * Verifies Ollama container health and GPU visibility, then pulls `hermes3:8b` and `nomic-embed-text`.
2. **`scripts/setup-speaches.sh`**
   * Verifies CUDA audio container health and downloads the local `faster-whisper-small` STT and `Kokoro-82M` TTS models into the audio cache volume.
3. **`scripts/setup-n8n.sh`**
   * Generates n8n's local encryption key, configures the air-gapped environment variables, verifies `/vault` write permissions, and optionally imports starter webhook workflows via the n8n CLI.
4. **`scripts/setup-voice.sh`**
   * Initializes the Pipecat WebRTC voice service configuration, validates Silero VAD parameters, and verifies connectivity to Ollama, Speaches, and `/vault`.
5. **`scripts/setup-hermes.sh`**
   * Scaffolds Hermes Agent's workspace config, links it to local Ollama and `/vault`, and sets up optional Telegram/WhatsApp/mobile pairing settings.
6. **`scripts/setup-dsh.sh`**
   * Initializes DeepSeek Harness's Cordis plugin directory, points its local AI provider plugin at Ollama, and sandboxes its workspace path to `/vault`.

### C. Phased Rollout Order
Building and testing one layer at a time keeps debugging effortless:
* **Phase 1 — Core Inference & Vault:** Bring up `ollama` + `/vault` mount and run `setup-ollama.sh`.
* **Phase 2 — Full-Duplex Voice:** Bring up `speaches` + `voice-agent`, run their two setup scripts, and test live WebRTC barge-in conversation against your Obsidian notes.
* **Phase 3 — Offline Action Bus:** Bring up isolated `n8n`, run `setup-n8n.sh`, and test local webhook actions writing to Obsidian.
* **Phase 4 — Swappable Desktop & Mobile Heads:** Enable `hermes-agent` and/or `dsh` profiles, run their setup scripts, and pair your mobile app or Telegram bot.