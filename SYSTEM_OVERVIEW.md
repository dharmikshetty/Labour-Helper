# Labour Voice Assistant: End-to-End Overview

## What This Project Does

This project is a voice-enabled assistant for food ration eligibility and government benefit discovery.

It supports:

- Text chat from the browser
- Voice input from the browser microphone
- Voice output generated from the assistant's response
- Tool use through an MCP server
- Website crawling and semantic search through Dockerized services

The app is split into a few clear layers:

1. Frontend UI in `frontend/`
2. FastAPI application in `api.py`
3. MCP tool server in `server.py`
4. Voice utilities in `voice_utils.py`
5. Optional CLI agent in `agent.py`
6. Docker-backed crawler/vector infrastructure

---

## High-Level Request Flow

### Text flow

1. User types a message in the browser.
2. `frontend/app.js` sends it to `POST /chat`.
3. `api.py` passes the prompt to the LangGraph agent.
4. The agent may call tools exposed by `server.py`.
5. The final answer is returned as JSON.
6. `api.py` also sends that answer to Sarvam TTS.
7. The browser receives:
   - `text_response`
   - `audio_url`
   - `audio_status`
8. The frontend renders the text and plays the audio if available.

### Voice flow

1. User records audio in the browser using `MediaRecorder`.
2. `frontend/app.js` uploads the recorded file to `POST /chat`.
3. `api.py` saves the uploaded file with the correct extension.
4. `voice_utils.py` sends the audio to Sarvam Speech-to-Text.
5. The transcript becomes the prompt for the agent.
6. The agent produces a response.
7. `voice_utils.py` sends the response text to Sarvam Text-to-Speech.
8. The frontend shows:
   - the transcribed user text
   - the assistant text reply
   - the audio player for the synthesized voice

---

## Main Files

## `api.py`

This is the main web server.

Responsibilities:

- Starts the FastAPI app
- Initializes the MCP client and LangGraph agent during startup
- Accepts text and audio requests on `/chat`
- Calls transcription when audio is uploaded
- Calls the LangGraph agent
- Calls speech synthesis for the final answer
- Serves the generated audio at `/audio`
- Serves the frontend static files

Important endpoints:

- `POST /chat`
  - Accepts form data with either:
    - `text`
    - `audio`
  - Returns JSON containing:
    - `input_prompt`
    - `text_response`
    - `audio_url`
    - `audio_status`

- `GET /audio`
  - Serves `output.wav`

- `GET /favicon.ico`
  - Returns `204 No Content` to suppress browser favicon 404 noise

Agent startup in `lifespan(...)`:

- Builds `MultiServerMCPClient`
- Connects to `server.py` over stdio
- Loads tools from the MCP server
- Creates a `ChatOllama(model="qwen2.5:latest")`
- Wraps everything with `create_react_agent(...)`

---

## `server.py`

This file exposes tools through FastMCP.

It is not the FastAPI server. It is the MCP tool server used by the agent.

Current tools:

- `check_ration_eligibility(state, annual_income, family_size)`
- `get_government_benefits(category, state)`
- `crawl_and_search_website(url, query)`

### Tool 1: `check_ration_eligibility`

This uses simple rule-based logic to classify a user into:

- `AAY`
- `PHH`
- `APL / None`

based on annual income and family size.

### Tool 2: `get_government_benefits`

This returns a mocked list of schemes based on categories like:

- farmer
- widow
- student
- senior citizen

### Tool 3: `crawl_and_search_website`

This is the most infrastructure-heavy tool.

Flow:

1. Normalize the input URL
2. Generate crawler config under `crawler_config/crawl-config.yml`
3. Ensure Milvus is reachable
4. Run Elastic Open Web Crawler through Docker
5. Extract page content from crawler console output
6. Split content into chunks
7. Generate embeddings with Ollama
8. Store vectors in Milvus
9. Search Milvus with the user query
10. Return the top matching snippets

### Docker usage in `server.py`

Elastic crawler image:

- `docker.elastic.co/integrations/crawler:latest`

Milvus stack:

- `milvusdb/milvus:v2.3.21`
- `minio/minio:RELEASE.2023-03-20T20-16-18Z`
- `quay.io/coreos/etcd:v3.5.5`

### Why Milvus uses `pymilvus.MilvusClient`

The project originally tried `langchain_milvus`, but runtime connection handling was failing in this environment.

The current implementation uses `MilvusClient` directly because it worked reliably with the running Dockerized Milvus instance.

---

## `voice_utils.py`

This file handles all Sarvam voice operations.

### `get_client()`

Creates a `SarvamAI` client from `SARVAM_API_KEY`.

If the key is missing, voice features are disabled.

### `transcribe_audio(file_path)`

Uses Sarvam Speech-to-Text:

- model: `saaras:v3`
- mode: `transcribe`

Returns transcript text.

### `detect_language_code(text)`

Infers TTS language from the response text script.

Current mappings:

- English/Latin -> `en-IN`
- Devanagari -> `hi-IN`
- Bengali -> `bn-IN`
- Gujarati -> `gu-IN`
- Gurmukhi -> `pa-IN`
- Kannada -> `kn-IN`
- Malayalam -> `ml-IN`
- Odia -> `od-IN`
- Tamil -> `ta-IN`
- Telugu -> `te-IN`

Note:

- This is script-based, not full language detection.
- All Devanagari text currently maps to Hindi TTS.

### `synthesize_speech(text, output_path, lang_code, speaker)`

Uses Sarvam Text-to-Speech:

- model: `bulbul:v3`
- speaker: default `priya`

Important implementation detail:

- Sarvam returns base64 audio in `response.audios`
- The code decodes `response.audios[0]`
- The result is written to `output.wav`

---

## `frontend/index.html`

Defines the browser UI:

- App shell
- Chat window
- Message list
- Text input
- Microphone button
- Send button
- Audio player
- Status lines

The browser also automatically asks for `/favicon.ico`, which is why you saw that request in logs.

---

## `frontend/app.js`

This is the main browser behavior.

Responsibilities:

- Send text messages
- Record microphone input with `MediaRecorder`
- Upload audio files
- Render user and assistant messages
- Show loading state
- Show transcript text for voice messages
- Play synthesized audio
- Show audio status if autoplay fails

### Text message path

When the form is submitted:

1. Read text input
2. POST form data to `/chat`
3. Render assistant response
4. Use returned `audio_url` if present

### Voice message path

When the mic button is used:

1. Start `MediaRecorder`
2. Record chunks from the microphone
3. Stop recording on second click
4. Build a `Blob` with the real recorded MIME type
5. Upload it with the matching filename extension
6. Render `input_prompt` as the user message
7. Render the assistant response
8. Play returned audio if available

### Why the transcript now shows instead of `[Sent Voice Message]`

The backend was already returning `input_prompt`.

The frontend was updated to use:

- `data.input_prompt || '[Sent Voice Message]'`

for the user bubble after a voice upload.

---

## `frontend/styles.css`

This file controls layout and styling for:

- main app shell
- message bubbles
- buttons
- audio/status area
- chat layout and responsiveness

It is purely presentational.

---

## `agent.py`

This is a CLI version of the assistant.

It is separate from the browser app.

It:

- connects to the same MCP server
- uses the same Ollama model
- supports text input
- supports `.wav` file input
- synthesizes output voice to `output.wav`

Useful for local terminal testing without the browser.

---

## `docker-compose.milvus.yml`

This defines the local Milvus stack used by the crawler tool.

Services:

- `etcd`
- `minio`
- `standalone` Milvus

Ports:

- `19530` for Milvus
- `9091` for Milvus UI
- `9000` and `9001` for MinIO

---

## `crawler_config/`

This directory holds generated crawler config files.

Current important file:

- `crawler_config/crawl-config.yml`

This is written dynamically before running the Elastic crawler container.

---

## Model and Service Dependencies

### Ollama

Used for:

- chat reasoning with `qwen2.5:latest`
- embeddings with `qwen3-embedding:latest`

### Sarvam

Used for:

- speech-to-text
- text-to-speech

### Docker

Used for:

- Elastic web crawler
- Milvus vector database stack

### MCP / LangGraph

Used for:

- exposing local tools
- agent tool calling
- stdio-based integration between the API process and the MCP tool server

---

## Common Runtime Behaviors

### `GET /favicon.ico 404`

Browsers automatically request a favicon.

That log used to appear because there was no favicon route or asset.

The app now returns `204 No Content`, so it is harmless and should stop showing as a 404.

### `GET /audio ... 206 Partial Content`

This is normal.

Browsers often request audio with range headers for streaming/seek support, so `206 Partial Content` is expected.

### Audio playback error in the browser

Previously this happened because the server wrote invalid bytes to `output.wav`.

That was fixed by decoding Sarvam's `audios[0]` field correctly.

---

## Current Limitations

- Benefit and eligibility logic is mostly mocked, not production-grade government data
- Language detection for TTS is script-based rather than full linguistic detection
- A single shared `output.wav` file is reused, so concurrent users would conflict
- Crawl results are stored per URL collection but still use simple chunk retrieval logic
- Audio files are handled through temporary files rather than a more robust media pipeline

---

## Suggested Next Improvements

1. Replace mocked benefits logic with verified government datasets or APIs
2. Store per-request synthesized audio files instead of one shared `output.wav`
3. Add stronger language detection for Devanagari-based languages
4. Add tests for:
   - transcription flow
   - TTS flow
   - crawler output parsing
   - frontend voice-message rendering
5. Add structured logging around voice and tool execution

