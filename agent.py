import asyncio
import os
from dotenv import load_dotenv

from langchain_ollama import ChatOllama
from langgraph.prebuilt import create_react_agent
from langchain_mcp_adapters.client import MultiServerMCPClient

from voice_utils import transcribe_audio, synthesize_speech

# Load environment variables from .env
load_dotenv()


async def main():
    # Configure the FastMCP server connection via stdio
    # Assumes server.py is in the same directory
    server_params = {
        "ration_benefits_server": {
            "command": "python",
            "args": ["server.py"],
            "transport": "stdio",
        }
    }

    print("Initializing MultiServerMCPClient and connecting to MCP server...")

    client = MultiServerMCPClient(server_params)
    # Fetch the tools exposed by server.py
    tools = await client.get_tools()
    print(f"Successfully loaded {len(tools)} tools from MCP server.")

    # Initialize the language model
    model = ChatOllama(model="qwen2.5:latest")

    system_prompt = (
        "You are a helpful assistant for underprivileged people in India. "
        "Your goal is to help them find food ration eligibility and government benefits. "
        "You must use the provided tools to lookup specific information. "
        "When using information from a website, always mention the source URL in your answer. "
        "Keep your answers concise, empathetic, and easy to understand, as they will be spoken aloud via text-to-speech. "
        "Respond in English or the language the user prompts you in."
    )

    # Create the LangGraph agent
    agent = create_react_agent(model, tools, prompt=system_prompt)

    print("\n" + "=" * 50)
    print("Agent ready!")
    print("Type your message directly, or provide the path to a .wav file (e.g., 'input.wav').")
    print("Type 'exit' or 'quit' to stop.")
     print("=" * 50 + "\n")

      while True:
           try:
                user_input = input("\nYou: ").strip()

                if not user_input:
                    continue

                if user_input.lower() in ['exit', 'quit']:
                    print("Goodbye!")
                    break

                # Check if user provided an audio file
                if user_input.endswith('.wav'):
                    if not os.path.exists(user_input):
                        print(f"File not found: {user_input}")
                        continue

                    print(f"🎙️ Transcribing audio from {user_input}...")
                    text = transcribe_audio(user_input)
                    print(f"📝 Transcribed Text: {text}")

                    if "[Error" in text or "Failed" in text:
                        continue
                    prompt = text
                else:
                    prompt = user_input

                print("🤖 Agent is thinking...")

                # Invoke the LangGraph agent
                response = await agent.ainvoke({"messages": [("user", prompt)]})

                # Extract the final response content
                final_answer = response["messages"][-1].content
                print(f"\nAgent: {final_answer}\n")

                # Synthesize the response back to audio
                output_wav = "output.wav"
                print(f"🔊 Synthesizing voice response...")
                success = synthesize_speech(final_answer, output_wav)

                if success:
                    print(f"✅ Voice response saved to '{output_wav}'.")
                else:
                    print("⚠️ Failed to synthesize voice response.")

            except KeyboardInterrupt:
                print("\nGoodbye!")
                break
            except Exception as e:
                print(f"\nError encountered: {e}")

if __name__ == "__main__":
    asyncio.run(main())
