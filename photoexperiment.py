import requests
import json
import base64
import os
import threading
import time
#import exif
from PIL import Image, ImageOps
import datetime
from typing import Optional
import shutil
from pathlib import Path
from openpyxl import load_workbook
import re  # Used for advanced regex parsing
import platform
import subprocess
import socket

import exifread
from exiftool import ExifToolHelper

config_platform = []

OLLAMA_API_URL = "http://localhost:11434/api/generate"
LM_Studio_API_URL = "http://localhost:1234/v1/chat/completions"
LLAMA_CPP_API_URL = "http://localhost:8080/v1/chat/completions"
MODEL_NAME = "gemma4"



def encode_image_to_base64(image_path: str) -> str | None:
    """Reads a local image file and encodes it into a Base64 string."""
    if not os.path.exists(image_path):
        print(f"Error: Image file not found at {image_path}")
        return None

    try:
        with open(image_path, "rb") as image_file:
            return base64.b64encode(image_file.read()).decode('utf-8')
    except Exception as e:
        print(f"Error encoding image {image_path}: {e}")
        return None


def check_llm_status(service_type, ip):
    """
    Checks a single IP for a specific LLM service.
    Returns: {service_type: True/False}
    """
    if service_type.lower().strip() == "claude":
        # Claude is a cloud API: "online" means credentials work. ip is ignored.
        return {"service": service_type, "address": "api.anthropic.com", "online": check_claude_status()}
    if service_type.lower().strip() == "gemini":
        return {"service": service_type, "address": "generativelanguage.googleapis.com", "online": check_gemini_status()}

    port_map = {
        "ollama": 11434,
        "lm studio": 1234,
        "llama.cpp": 8080
    }

    # Get port, default to 0 if service not found (will result in False)
    port = port_map.get(service_type.lower().strip(), 0)

    # Initialize socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(1.0)

    # Perform check (0 means port is open/online)
    is_online = sock.connect_ex((ip, port)) == 0

    sock.close()

    return {"service": service_type, "address": ip, "online": is_online}

#def generic_image_request(image_path: str, model: str, prompt_text: str):
#    """
#    Sends an image to the local Ollama model with a custom prompt and returns the raw response.
#
#    Args:
#        image_path (str): The local path to the image file.
#        model (str): The name of the Ollama model to use.
#        prompt_text (str): The custom prompt to guide the model's response.
#
#    Returns:
#        Optional[str]: The raw response from the model, or None if an error occurs.
#    """
#    start_time = time.perf_counter()
#    base64_image = encode_image_to_base64(image_path)
#    if not base64_image:
#        return None
#
#    payload = {
#        "model": model,
#        "prompt": prompt_text,
#        "stream": False,  # We wait for the full response
#        "images": [base64_image],
#        "options": {
#            "temperature": 0.1  # Keep temperature low for factual extraction
#        }
#    }
#
#    print(f"\n🧠 Sending image {image_path} to {model} via Ollama with custom prompt...")
#    print(f"Prompt:\n{prompt_text}\n")
#
#    try:
#        response = requests.post(OLLAMA_API_URL, json=payload)
#        response.raise_for_status()
#
#        data = response.json()
#        raw_response = data.get("response", "")
#
#        if not raw_response:
#            print("❌ Error: The model returned an empty response.")
#            return None
#        end_time = time.perf_counter()
#        print(f"The \"thinking\" operation took {end_time - start_time:4f} seconds using {model}.")
#        return raw_response.strip()
#
#    except requests.exceptions.ConnectionError:
#        print("\n🛑 CONNECTION ERROR:")
#        print("Could not connect to Ollama. Please ensure the Ollama service is running locally.")
#        return None
#    except requests.exceptions.HTTPError as e:
#        print(f"\n🛑 HTTP ERROR: Could not communicate with Ollama. Status code: {e.response.status_code}")
#        print("Ensure the model specified in the code exists and is pulled locally.")
#        return None
#    except Exception as e:
#        print(f"\n🛑 An unexpected error occurred during API processing: {e}")
#        return None

def get_available_models(server_type, ip):
    """
    Fetches the list of available models from the specified LLM server.
    """
    if server_type.lower().strip() == "claude":
        return get_claude_models()
    if server_type.lower().strip() == "gemini":
        return get_gemini_models()

    port_map ={"ollama": 11434, "lm studio": 1234, "llama.cpp": 8080}
    port = port_map.get(server_type.lower().strip(), 0)
    if port == 0: return []

    try:
        if server_type.lower() == "ollama":
            # Ollama specific tags endpoint
            url = f"http://{ip}:{port}/api/tags"
            response = requests.get(url, timeout=2)
            if response.status_code == 200:
                models_data = response.json().get("models", [])
                return [m.get("name") for m in models_data]
        else:
            # OpenAI-compatible endpoint (LM Studio/llama.cpp)
            url = f"http://{ip}:{port}/v1/models"
            response = requests.get(url, timeout=2)
            if response.status_code == 200:
                models_data = response.json().get("data", [])
                return [m.get("id") for m in models_data]
    except Exception as e:
        print(f"Error fetching models: {e}")

    return []

# --- Combined analysis: one request returns genre, description, keywords and location ---
PHOTO_ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "genre": {"type": "string"},
        "description": {"type": "string"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "location": {"type": "string"},
    },
    "required": ["genre", "description", "keywords", "location"],
    "additionalProperties": False,
}

COMBINED_PHOTO_PROMPT = (
    "You are an expert photography critic and computer vision assistant. Analyze the provided image "
    "and respond ONLY with a JSON object with these fields:\n"
    '- "genre": the primary genre of photography, name only (e.g. "Landscape Photography", "Street Photography").\n'
    '- "description": one short sentence describing what you see. Don\'t use superlatives.\n'
    '- "keywords": a list of every distinct, primary object you can see (e.g. ["dog", "chair", "window"]).\n'
    '- "location": the location, strictly formatted as "country, location, site". '
    "Replace any item that cannot be determined with 'undetermined'.\n"
    "No preamble, no explanation, no markdown."
)


def parse_photo_analysis(text: str | None) -> dict | None:
    """
    Parses the combined-analysis reply into {"Genre", "Description", "Keywords", "Location"}.
    Keywords is returned as a comma-separated string, matching the single-prompt replies.
    Tolerates markdown code fences and text around the JSON. Returns None if unusable.
    """
    if not text:
        return None
    match = re.search(r"\{.*\}", text, re.DOTALL)  # first '{' to last '}'
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not all(k in data for k in ("genre", "description", "keywords", "location")):
        return None

    keywords = data["keywords"]
    if isinstance(keywords, list):
        keywords = ", ".join(str(k).strip() for k in keywords if str(k).strip())
    return {
        "Genre": str(data["genre"]).strip(),
        "Description": str(data["description"]).strip(),
        "Keywords": str(keywords).strip(),
        "Location": str(data["location"]).strip(),
    }


def generic_image_request(image_path: str, model: str, prompt_text: str, url: str = OLLAMA_API_URL,
                          json_schema: dict | None = None):
    """
    Sends an image to a local LLM model.
    Automatically detects if the target is Ollama or OpenAI-compatible (LM Studio/llama.cpp).
    If json_schema is given, asks the server to constrain its reply to that schema.
    """
    start_time = time.perf_counter()
    base64_image = encode_image_to_base64(image_path)
    if not base64_image:
        return None

    # --- ROUTING LOGIC: Determine Payload Format ---
    if "/v1/chat/completions" in url:
        # LM Studio / llama.cpp (OpenAI Format)
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt_text},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}}
                    ]
                }
            ],
            "temperature": 0.1
        }
        if json_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "photo_analysis", "strict": True, "schema": json_schema},
            }
    else:
        # Ollama Format
        payload = {
            "model": model,
            "prompt": prompt_text,
            "stream": False,
            "images": [base64_image],
            "options": {"temperature": 0.1}
        }
        if json_schema:
            payload["format"] = json_schema

    try:
        response = requests.post(url, json=payload)
        response.raise_for_status()
        data = response.json()

        # --- RESPONSE PARSING: Different servers return data in different places ---
        if "/v1/chat/completions" in url:
            # Parse OpenAI format
            choices = data.get("choices", [])
            raw_response = choices[0].get("message", {}).get("content", "") if choices else ""
        else:
            # Parse Ollama format
            raw_response = data.get("response", "")

        if not raw_response:
            print("❌ Error: The model returned an empty response.")
            return None

        end_time = time.perf_counter()
        print(f"The \"thinking\" operation took {end_time - start_time:.4f} seconds using {model}.")
        return raw_response.strip()

    except requests.exceptions.ConnectionError:
        print(f"\n🛑 CONNECTION ERROR: Could not connect to the server at {url}. Please ensure the service is running.")
        return None
    except requests.exceptions.HTTPError as e:
        print(f"\n🛑 HTTP ERROR: Could not communicate with the server at {url}. Status code: {e.response.status_code}")
        print("Ensure the model specified in the code exists and is loaded in your server.")
        return None
    except Exception as e:
        print(f"\n🛑 An unexpected error occurred during API processing: {e}")
        return None


# --- Claude (Anthropic API) support ---
# Credentials come from the environment: ANTHROPIC_API_KEY, or an `ant auth login` profile.
CLAUDE_DEFAULT_MODEL = "claude-opus-5-5"
# Models that accept server-side refusal fallbacks (fallbacks="default").
CLAUDE_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
# Long edge (px) images are downscaled to before upload. Keeps camera JPEGs under the
# API's per-image size limit; the model doesn't need full sensor resolution for these prompts.
CLOUD_MAX_IMAGE_EDGE = 2000

_claude_client = None


def _get_claude_client():
    global _claude_client
    if _claude_client is None:
        import anthropic
        _claude_client = anthropic.Anthropic()
    return _claude_client


def check_claude_status() -> bool:
    """Returns True if the Anthropic SDK is installed and the credentials are accepted."""
    try:
        _get_claude_client().models.list(limit=1)
        return True
    except Exception as e:
        print(f"Claude status check failed: {e}")
        return False


def get_claude_models() -> list:
    """Lists available Claude model IDs, with the default model first."""
    try:
        models = [m.id for m in _get_claude_client().models.list()]
    except Exception as e:
        print(f"Could not list Claude models: {e}")
        return []
    if CLAUDE_DEFAULT_MODEL in models:
        models.remove(CLAUDE_DEFAULT_MODEL)
        models.insert(0, CLAUDE_DEFAULT_MODEL)
    return models


def _encode_image_for_cloud(image_path: str) -> str | None:
    """Downscales the image (keeping orientation) and returns it as base64 JPEG."""
    import io
    try:
        with Image.open(image_path) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.thumbnail((CLOUD_MAX_IMAGE_EDGE, CLOUD_MAX_IMAGE_EDGE))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=90)
            return base64.standard_b64encode(buf.getvalue()).decode("utf-8")
    except Exception as e:
        print(f"Error preparing image {image_path} for upload: {e}")
        return None


def claude_image_request(image_path: str, model: str, prompt_text: str,
                         json_schema: dict | None = None) -> str | None:
    """
    Sends an image and prompt to Claude. Returns the text response, or None on failure.
    If json_schema is given, uses structured outputs so the reply is valid JSON for that schema.
    """
    import anthropic
    start_time = time.perf_counter()
    image_b64 = _encode_image_for_cloud(image_path)
    if not image_b64:
        return None

    request = dict(
        model=model or CLAUDE_DEFAULT_MODEL,
        max_tokens=16000,
        messages=[{
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
                {"type": "text", "text": prompt_text},
            ],
        }],
    )
    if json_schema:
        request["output_config"] = {"format": {"type": "json_schema", "schema": json_schema}}
    try:
        client = _get_claude_client()
        if request["model"] in CLAUDE_FALLBACK_MODELS:
            # If the model declines, the API retries on a fallback model in the same call.
            response = client.beta.messages.create(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **request
            )
        else:
            response = client.messages.create(**request)
    except anthropic.AuthenticationError:
        print("\n🛑 Claude: invalid or missing credentials. Set ANTHROPIC_API_KEY or run `ant auth login`.")
        return None
    except anthropic.NotFoundError:
        print(f"\n🛑 Claude: model '{request['model']}' not found.")
        return None
    except anthropic.RateLimitError:
        print("\n🛑 Claude: rate limited. Try again shortly.")
        return None
    except anthropic.APIStatusError as e:
        print(f"\n🛑 Claude API error ({e.status_code}): {e.message}")
        return None
    except anthropic.APIConnectionError:
        print("\n🛑 Claude: could not reach api.anthropic.com. Check your internet connection.")
        return None

    if response.stop_reason == "refusal":
        print("❌ Claude declined this request.")
        return None
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        print("❌ Error: Claude returned an empty response.")
        return None
    print(f"The \"thinking\" operation took {time.perf_counter() - start_time:.4f} seconds using {request['model']}.")
    return text


# --- Gemini (Google API) support ---
# The key comes from the environment: GEMINI_API_KEY, or GOOGLE_API_KEY.
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_DEFAULT_MODEL = "gemini-3.8-flash"
# Models that support generateContent but don't do image-in, text-out chat.
GEMINI_EXCLUDED_MODELS = ("embedding", "tts", "audio", "image", "live", "robotics", "computer-use", "lyria", "veo", "imagen")


def _gemini_headers() -> dict:
    key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("no API key. Set GEMINI_API_KEY.")
    return {"x-goog-api-key": key}


def _gemini_error(response) -> str:
    """Returns the API's own error message, or the raw text if the body isn't the usual JSON."""
    try:
        return response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return response.text[:300]


def check_gemini_status() -> bool:
    """Returns True if a Gemini API key is set and accepted."""
    try:
        response = requests.get(f"{GEMINI_API_BASE}/models", headers=_gemini_headers(),
                                params={"pageSize": 1}, timeout=10)
        if response.ok:
            return True
        print(f"Gemini status check failed ({response.status_code}): {_gemini_error(response)}")
    except Exception as e:
        print(f"Gemini status check failed: {e}")
    return False


def get_gemini_models() -> list:
    """Lists Gemini model IDs usable for photo analysis, with the default model first."""
    models = []
    params = {"pageSize": 1000}
    try:
        while True:
            response = requests.get(f"{GEMINI_API_BASE}/models", headers=_gemini_headers(),
                                    params=params, timeout=10)
            if not response.ok:
                print(f"Could not list Gemini models ({response.status_code}): {_gemini_error(response)}")
                return []
            data = response.json()
            for m in data.get("models", []):
                name = m.get("name", "").removeprefix("models/")
                if (name.startswith("gemini")
                        and "generateContent" in m.get("supportedGenerationMethods", [])
                        and not any(x in name for x in GEMINI_EXCLUDED_MODELS)):
                    models.append(name)
            if not data.get("nextPageToken"):
                break
            params["pageToken"] = data["nextPageToken"]
    except Exception as e:
        print(f"Could not list Gemini models: {e}")
        return []
    if GEMINI_DEFAULT_MODEL in models:
        models.remove(GEMINI_DEFAULT_MODEL)
        models.insert(0, GEMINI_DEFAULT_MODEL)
    return models


def gemini_image_request(image_path: str, model: str, prompt_text: str,
                         json_schema: dict | None = None) -> str | None:
    """
    Sends an image and prompt to Gemini. Returns the text response, or None on failure.
    If json_schema is given, uses structured output so the reply is valid JSON for that schema.
    """
    start_time = time.perf_counter()
    image_b64 = _encode_image_for_cloud(image_path)
    if not image_b64:
        return None

    model = model or GEMINI_DEFAULT_MODEL
    payload = {
        "contents": [{
            "role": "user",
            "parts": [
                {"inlineData": {"mimeType": "image/jpeg", "data": image_b64}},
                {"text": prompt_text},
            ],
        }],
    }
    if json_schema:
        payload["generationConfig"] = {
            "responseMimeType": "application/json",
            "responseJsonSchema": json_schema,
        }
    try:
        response = requests.post(f"{GEMINI_API_BASE}/models/{model}:generateContent",
                                 headers=_gemini_headers(), json=payload, timeout=300)
        if not response.ok:
            print(f"\n🛑 Gemini API error ({response.status_code}): {_gemini_error(response)}")
            return None
        data = response.json()
    except Exception as e:
        print(f"\n🛑 Gemini request failed: {e}")
        return None

    candidates = data.get("candidates") or []
    if not candidates:
        reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates returned")
        print(f"❌ Gemini declined this request: {reason}")
        return None
    finish_reason = candidates[0].get("finishReason")
    if finish_reason not in (None, "STOP"):  # blocked or cut off, so the text can't be trusted
        print(f"❌ Gemini stopped early: {finish_reason}")
        return None
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not text:
        print("❌ Error: Gemini returned an empty response.")
        return None
    print(f"The \"thinking\" operation took {time.perf_counter() - start_time:.4f} seconds using {model}.")
    return text


def make_square(path, border_color=(0, 0, 0)):
    """
    Adds borders to images to make them square and saves them as JPEGs.

    :param path: full path to image.
    :param border_color: Tuple (R, G, B) for the border color.
    """
    try:
        with Image.open(path) as img:
            # Convert to RGB to ensure JPEG compatibility (handles RGBA/PNG)
            if img.mode != 'RGB':
                img = img.convert('RGB')

            width, height = img.size

            if width == height:
                # Already square, but we still save with prefix as requested
                new_img = img
            elif width > height:
                # Landscape: add borders to top and bottom
                diff = width - height
                padding = (0, diff // 2, 0, diff - (diff // 2))
                new_img = ImageOps.expand(img, padding, fill=border_color)
            else:
                # Portrait: add borders to left and right
                diff = height - width
                padding = (diff // 2, 0, diff - (diff // 2), 0)
                new_img = ImageOps.expand(img, padding, fill=border_color)

            # Construct new filename
            directory = os.path.dirname(path)
            filename = os.path.basename(path)
            name_wo_ext = os.path.splitext(filename)[0]
            new_filename = f"ig_{name_wo_ext}.jpg"
            save_path = os.path.join(directory, new_filename)

            # Save as JPEG
            new_img.save(save_path, "JPEG", quality=95)
            print(f"Processed: {new_filename}")
            return new_filename
    except Exception as e:
        print(f"Error processing {path}: {e}")



# generated using Gemini
def reveal_in_file_manager(file_path):
    """
    Opens the file manager, selects the given file, and handles
    cross-platform differences.
    """
    # Absolute path is required for system commands to work reliably
    file_path = os.path.abspath(file_path)

    if not os.path.exists(file_path):
        print(f"Error: The path {file_path} does not exist.")
        return

    current_os = platform.system()

    try:
        if current_os == "Windows":
            # /select, allows highlighting the file rather than just opening the folder
            subprocess.run(['explorer', '/select,', file_path])

        elif current_os == "Darwin":  # macOS
            # -R (reveal) opens the parent folder and selects the file
            subprocess.run(['open', '-R', file_path])

        elif current_os == "Linux":
            # Linux is fragmented; dbus is the most reliable way to 'highlight'
            # otherwise, we default to opening the folder using xdg-open.
            try:
                subprocess.run([
                    'dbus-send', '--session', '--dest=org.freedesktop.FileManager1',
                    '--type=method_call', '/org/freedesktop/FileManager1',
                    'org.freedesktop.FileManager1.ShowItems',
                    f'array:string:"file://{file_path}"', 'string:""'
                ], check=True)
            except (subprocess.CalledProcessError, FileNotFoundError):
                # Fallback: Just open the folder without selecting the file
                subprocess.run(['xdg-open', os.path.dirname(file_path)])

        else:
            print(f"Unsupported OS: {current_os}")

    except Exception as e:
        print(f"Failed to open file manager: {e}")


def process_visual_prompts(
        prompts,
        images=None,
        runner="ollama",
        model_name="llava",
        timeout=30,
        background_tasks=None,
        callback=None
):
    """
    Framework to run LLM visual inference while executing concurrent background tasks.

    Args:
        background_tasks (list): List of functions to run in the background.
        callback (callable): A function to run after each prompt-image pair completes.
    """

    # 1. Start Background Tasks
    # These run concurrently with the LLM processing
    if background_tasks:
        for task in background_tasks:
            thread = threading.Thread(target=task, daemon=True)
            thread.start()

    results = []
    image_paths = images if images else [None]

    for img_path in image_paths:
        img_b64 = None

        # Defensive check for file
        if img_path and os.path.exists(img_path):
            with open(img_path, "rb") as image_file:
                img_b64 = base64.b64encode(image_file.read()).decode('utf-8')

        for prompt in prompts:
            response_data = {"image": img_path, "prompt": prompt, "response": None}

            # API Routing Logic
            if runner.lower() == "ollama":
                url = "http://localhost:11434/api/generate"
                payload = {"model": model_name, "prompt": prompt, "images": [img_b64] if img_b64 else [],
                           "stream": False}
            else:
                port = "1234" if runner.lower() == "lm_studio" else "8080"
                url = f"http://localhost:{port}/v1/chat/completions"
                content = [{"type": "text", "text": prompt}]
                if img_b64:
                    content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}})
                payload = {"model": model_name, "messages": [{"role": "user", "content": content}]}

            # Network Request with Timeout handling
            try:
                res = requests.post(url, json=payload, timeout=timeout)
                if res.status_code == 200:
                    json_res = res.json()
                    if runner.lower() == "ollama":
                        response_data["response"] = json_res.get("response")
                    else:
                        choices = json_res.get("choices", [])
                        if choices:
                            response_data["response"] = choices[0].get("message", {}).get("content")
                else:
                    response_data["error"] = f"Server Error: {res.status_code}"
            except requests.exceptions.Timeout:
                response_data["error"] = "Timed out"
            except requests.exceptions.RequestException:
                response_data["error"] = "Connection failed"

            # 2. Run Callback (if provided)
            # This allows the framework to 'report back' as it works
            if callback:
                callback(response_data)

            results.append(response_data)

    return results




# --- Framework Usage Example ---

def log_system_status():
    """Example background task: logs something every 5 seconds."""
    for _ in range(10):
        print("... [Background Framework] Monitoring system resources ...")
        time.sleep(5)


def on_result_found(data):
    """Example callback: runs every time a prompt is finished."""
    print(f"--- [Callback] Finished processing {data['image']} ---")


def calculate_days_passed(year, month, day):
    """
    Calculate the days from today
    :param year:
    :param month:
    :param day:
    :return:
    """
    start_date = datetime.date(year, month, day)  # Create a date object for the start date
    today = datetime.date.today()  # Get today's date
    delta = today - start_date  # Subtract the dates to get a timedelta object
    return delta.days  # Return only the integer number of days

def add_row_to_excel(
        file_name: str,
        sheet_name: str,
        values: list,
        row_number: int = None,
        col_number: int = None,
) -> dict:
    """
    Add a new row to an existing Excel sheet.

    Args:
        file_name:   Path to the .xlsx file.
        sheet_name:  Name of the sheet to edit.
        values:      List of values to write into the row.
        row_number:  1-based row index. If None, the first empty row is used.
        col_number:  1-based starting column index. If None, the first empty
                     column in the target row is used.

    Returns:
        dict with keys:
            status       – "success" or "fail"
            message      – human-readable description
            file_name    – absolute path of the edited file
            sheet_name   – sheet that was modified
            row_number   – row that was written
            col_number   – starting column that was written
    """

    def _fail(msg):
        return {
            "status": "fail",
            "message": msg,
            "file_name": file_name,
            "sheet_name": sheet_name,
            "row_number": row_number,
            "col_number": col_number,
        }

    # ── 1. Resolve the file ──────────────────────────────────────────────────
    src = Path(file_name).resolve()
    if not src.exists():
        return _fail(f"File not found: {src}")
    if not src.suffix.lower() == ".xlsx":
        return _fail(f"File must be a .xlsx file: {src}")

    # ── 2. Build backup file name ────────────────────────────────────────────
    # Strip any trailing _YYYY-MM-DD or _YYYYMMDD already present in the stem
    stem = src.stem
    stem_clean = re.sub(r"_\d{4}-?\d{2}-?\d{2}$", "", stem)
    today_str = datetime.date.today().strftime("%Y-%m-%d")
    backup_name = f"{stem_clean}_{today_str}.xlsx"
    backup_path = src.parent / backup_name

    try:
        shutil.copy2(src, backup_path)
        print(f"Backup created: {backup_path}")
    except Exception as exc:
        return _fail(f"Could not create backup: {exc}")

    # ── 3. Open workbook ─────────────────────────────────────────────────────
    try:
        wb = load_workbook(src)
    except Exception as exc:
        return _fail(f"Could not open workbook: {exc}")

    if sheet_name not in wb.sheetnames:
        return _fail(
            f"Sheet '{sheet_name}' not found. "
            f"Available sheets: {wb.sheetnames}"
        )

    ws = wb[sheet_name]

    # ── 4. Determine row number ──────────────────────────────────────────────
    if row_number is None:
        # First row where every cell is empty (or one past the last used row)
        row_number = ws.max_row + 1
        for r in range(1, ws.max_row + 1):
            if all(ws.cell(row=r, column=c).value is None for c in range(1, ws.max_column + 2)):
                row_number = r
                break

    # ── 5. Determine starting column ─────────────────────────────────────────
    if col_number is None:
        # First column in the target row that is empty
        col_number = 1
        for c in range(1, ws.max_column + 2):
            if ws.cell(row=row_number, column=c).value is None:
                col_number = c
                break

    # ── 6. Write values ───────────────────────────────────────────────────────
    try:
        for offset, value in enumerate(values):
            ws.cell(row=row_number, column=col_number + offset, value=value)
        wb.save(src)
    except Exception as exc:
        return _fail(f"Could not write data: {exc}")

    return {
        "status": "success",
        "message": (
            f"Written {len(values)} value(s) starting at "
            f"row {row_number}, column {col_number}."
        ),
        "file_name": str(src),
        "sheet_name": sheet_name,
        "row_number": row_number,
        "col_number": col_number,
    }


# Usage:
# results = process_visual_prompts(
#     prompts=["Describe this"],
#     images=["test.jpg"],
#     background_tasks=[log_system_status],
#     callback=on_result_found
# )



# Galaxy phones have several lenses, so each model maps {real focal length: 35mm equivalent}.
# Only used when the photo has no FocalLengthIn35mmFormat tag. Keys are model prefixes,
# because the suffix varies by region (SM-G930F, SM-G930U, ...).
_GALAXY_S7 = {4.2: 26}
_GALAXY_S8 = {4.25: 26}
_GALAXY_S10 = {1.8: 12, 4.3: 26, 6.0: 52}
_GALAXY_S22 = {2.2: 13, 5.4: 23, 7.0: 70}
_GALAXY_S24 = {2.2: 13, 5.4: 24, 7.0: 67}
PHONE_LENSES = {
    "SM-G930": _GALAXY_S7,  # S7
    "SM-G935": _GALAXY_S7,  # S7 edge
    "SM-G950": _GALAXY_S8,  # S8
    "SM-G955": _GALAXY_S8,  # S8+
    "SM-G970": _GALAXY_S10,  # S10e
    "SM-G973": _GALAXY_S10,  # S10
    "SM-G975": _GALAXY_S10,  # S10+
    "SM-S901": _GALAXY_S22,  # S22
    "SM-S906": _GALAXY_S22,  # S22+
    "SM-S921": _GALAXY_S24,  # S24
    "SM-S926": _GALAXY_S24,  # S24+
}


def get_equivalent_focal_length(camera, focal_length, tagged_35mm, crop_factors):
    """
    Returns the 35mm-equivalent focal length. Order: crop-factor table, the photo's own
    FocalLengthIn35mmFormat tag, PHONE_LENSES, and finally the focal length unchanged.
    """
    if camera in crop_factors:
        return focal_length * crop_factors[camera]
    if isinstance(tagged_35mm, (int, float)) and tagged_35mm > 0:  # 0 means unknown
        return tagged_35mm
    if isinstance(focal_length, (int, float)):
        for prefix, lenses in PHONE_LENSES.items():
            if str(camera).startswith(prefix):
                nearest = min(lenses, key=lambda fl: abs(fl - focal_length))
                if abs(nearest - focal_length) <= 0.3:
                    return lenses[nearest]
    return focal_length


def get_photo_details2(image_path):
    datetime_now = datetime.datetime.now()
    now_date = str(datetime_now).split(" ")[0]
    now_time = str(datetime_now).split(" ")[1]
    day_of_week = datetime_now.strftime("%a")
    with ExifToolHelper() as et:
        metadata = et.get_metadata(image_path)[0]

        print("Camera Model:", metadata.get("EXIF:Model") or metadata.get("XMP:Model"))
        print("Lens Model:  ", metadata.get("EXIF:LensModel") or metadata.get("XMP:LensModel"))
        print("Focal Length:", metadata.get("EXIF:FocalLength"))
        crop_factors = {
            "Canon EOS 5D Mark IV": 1.0,  # Full Frame
            "ILCE - 7M3": 1.0,  # Full Frame
            "Canon EOS 40D": 1.6,
            "EOS 7D": 1.6,
            "X-T2": 1.5,
            "X-T3": 1.5,
            "X-T4": 1.5,
        }
        camera = metadata.get('EXIF:Model', 'N/A')
        lens = metadata.get('EXIF:LensModel', 'N/A')
        FL = metadata.get('EXIF:FocalLength', 'N/A')
        EFL = get_equivalent_focal_length(
            camera, FL, metadata.get('EXIF:FocalLengthIn35mmFormat'), crop_factors)
        date_taken = metadata.get('EXIF:DateTimeOriginal', 'N/A').split(" ")[0].replace(":","-")
        print(date_taken)
        exif_result = {
            "Camera": camera,
            "Lens": lens,
            "FL": FL,
            "EFL": EFL,
            "Genre": " ",  # Place holder
            "Date Taken": date_taken,
            "Date Posted": now_date,
            "Day Of Week": day_of_week,
            "Time Posted": now_time.split(".")[0],  # removing microseconds
            "Country": " ",  # Place holder
            "Path": image_path
        }
        return exif_result
