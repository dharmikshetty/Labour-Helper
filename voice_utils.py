import os
import base64
from typing import Optional
from sarvamai import SarvamAI

def get_client() -> Optional[SarvamAI]:
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key or api_key == "your_sarvam_api_key_here":
        print("Warning: SARVAM_API_KEY is missing or invalid. Voice capabilities are disabled.")
        return None
    return SarvamAI(api_subscription_key=api_key)

def transcribe_audio(file_path: str) -> str:
    """
    Transcribes audio from the given file using Sarvam AI speech-to-text.
    """
    client = get_client()
    if not client:
        return "[Audio Transcription Failed - No API Key]"

    try:
        with open(file_path, "rb") as f:
            response = client.speech_to_text.transcribe(
                file=f,
                model="saaras:v3",
                mode="transcribe"
            )
            # Handle potential response formats (dict or object)
            if isinstance(response, dict) and "transcript" in response:
                return response["transcript"]
            elif hasattr(response, "transcript"):
                return response.transcript
            else:
                return str(response)
    except Exception as e:
        print(f"Error during transcription: {e}")
        return f"[Error transcribing audio: {e}]"

def synthesize_speech(text: str, output_path: str, lang_code: str = "hi-IN", speaker: str = "priya") -> bool:
    """
    Synthesizes speech from text using Sarvam AI text-to-speech and saves it to output_path.
    """
    client = get_client()
    if not client:
        print("Skipping speech synthesis (No API Key).")
        return False

    try:
        response = client.text_to_speech.convert(
            text=text,
            target_language_code=lang_code,
            speaker=speaker,
            model="bulbul:v3"
        )
        
        # Handle potential response formats (dict or object)
        if hasattr(response, "audio_content"):
            audio_content = response.audio_content
        elif isinstance(response, dict) and "audio_content" in response:
            audio_content = response["audio_content"]
        else:
            audio_content = str(response)

        # Decode base64 to bytes and save
        audio_bytes = base64.b64decode(audio_content)
        with open(output_path, "wb") as f:
            f.write(audio_bytes)
        return True
    except Exception as e:
        print(f"Error during speech synthesis: {e}")
        return False
