import os
from dotenv import load_dotenv
load_dotenv()
import tempfile
from mimetypes import guess_extension
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from langchain_ollama import ChatOllama
from langgraph.prebuilt import create_react_agent
from langchain_mcp_adapters.client import MultiServerMCPClient

from voice_utils import detect_language_code, transcribe_audio, synthesize_speech

# Global variables to hold our MCP client and Agent
mcp_client = None
agent = None


def _uploaded_audio_suffix(audio: UploadFile) -> str:
    filename_suffix = Path(audio.filename or "").suffix.lower()
    if filename_suffix:
        return filename_suffix

    content_type = (audio.content_type or "").split(";")[0].strip().lower()
    guessed = guess_extension(content_type)
    if guessed == ".weba":
        return ".webm"
    if guessed:
        return guessed

    return ".bin"

@asynccontextmanager
async def lifespan(app: FastAPI):
    global mcp_client, agent
    
    server_params = {
        "ration_benefits_server": {
            "command": "python3",
            "args": ["server.py"],
            "transport": "stdio",
        }
    }
    
    # Initialize MultiServerMCPClient
    mcp_client = MultiServerMCPClient(server_params)
    
    tools = await mcp_client.get_tools()
    
    # Initialize LLM and Agent
    model = ChatOllama(model="qwen2.5:latest")
    system_prompt = (
        "You are a helpful assistant for underprivileged people in India. "
        "Your goal is to help them find food ration eligibility and government benefits. "
        "You must use the provided tools to lookup specific information. "
        "When using information from a website, always mention the source URL in your answer. "
        "Keep your answers concise, empathetic, and easy to understand, as they will be spoken aloud via text-to-speech. "
        "Respond in English or the language the user prompts you in."
    )
    
    agent = create_react_agent(model, tools, prompt=system_prompt)
    print("FastAPI: Agent and MCP client initialized successfully.")
    
    yield
    
    print("FastAPI: MCP client shutdown.")

app = FastAPI(lifespan=lifespan, title="LangGraph MCP Ration Voice Bot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.post("/chat")
async def chat_endpoint(
    text: str = Form(None),
    audio: UploadFile = File(None)
):
    """
    Accepts text or an audio file, processes via the LangGraph agent,
    and returns a text response along with a path to the synthesized audio.
    """
    if not text and not audio:
        raise HTTPException(status_code=400, detail="Must provide 'text' or 'audio'")
        
    prompt = text
    
    # 1. Process audio if provided
    if audio:
        with tempfile.NamedTemporaryFile(delete=False, suffix=_uploaded_audio_suffix(audio)) as tmp:
            content = await audio.read()
            tmp.write(content)
            tmp_path = tmp.name
            
        transcribed = transcribe_audio(tmp_path)
        os.unlink(tmp_path)
        
        if "[Error" in transcribed or "Failed" in transcribed:
            raise HTTPException(status_code=500, detail=f"Audio transcription failed: {transcribed}")
            
        prompt = transcribed

    if not prompt:
        raise HTTPException(status_code=400, detail="Empty prompt after processing")

    # 2. Invoke Agent
    try:
        response = await agent.ainvoke({"messages": [("user", prompt)]})
        final_answer = response["messages"][-1].content
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Agent error: {str(e)}")
        
    # 3. Synthesize Voice Response
    output_wav = "output.wav"
    success = synthesize_speech(
        final_answer,
        output_wav,
        lang_code=detect_language_code(final_answer),
    )
    
    return JSONResponse({
        "input_prompt": prompt,
        "text_response": final_answer,
        "audio_url": "/audio" if success else None,
        "audio_status": "Success" if success else "Failed to synthesize voice"
    })

@app.get("/audio")
async def get_audio():
    if os.path.exists("output.wav"):
        return FileResponse("output.wav", media_type="audio/wav")
    raise HTTPException(status_code=404, detail="Audio not found")


@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)

# Mount frontend at the root (must be after all other routes)
app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
