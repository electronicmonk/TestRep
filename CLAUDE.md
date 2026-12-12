# CLAUDE.md

This file guides Claude Code (claude.ai/code) when it works in this repository.

## Overview

"Project 365" is a one-photo-per-day logging tool for Windows. A Tkinter GUI takes an image and an `.xlsx` log file, then:
1. Reads EXIF data (camera, lens, focal length, date taken) with ExifTool.
2. Saves a square, black-padded copy named `ig_<name>.jpg` next to the original, for Instagram.
3. Opens Explorer with the original file selected.
4. Sends the image to a vision LLM — local (Ollama, LM Studio, llama.cpp) or a cloud API (Claude or Gemini) — for Genre, Description, Keywords, and Location. It first makes **one** request with `COMBINED_PHOTO_PROMPT` and `PHOTO_ANALYSIS_SCHEMA` from `photoexperiment.py`. The schema is sent as Ollama `format`, OpenAI `response_format`, Claude `output_config.format`, or Gemini `responseJsonSchema`, and `parse_photo_analysis` reads the reply. If that request fails or the reply can't be parsed, it falls back to the four separate prompts in `_run_process`, which keeps older servers and models working.
5. Writes everything as one row in the Excel sheet. Before writing, it makes a dated backup copy (`<stem>_YYYY-MM-DD.xlsx`).

## Files

- `Project365UI.py`: the main app (`PhotoUploadGUI`), which is the entry point. The `LLM_SERVERS` dict sets each server's port and default IP, and the LLM prompts are defined inline in `_run_process`. The work runs on a daemon thread. New UI updates should go through `self.root.after(0, ...)`; `self.log()` is the existing exception and is called directly from worker threads. The stop button sets `stop_requested`, which the thread checks between steps.
- `photoexperiment.py`: the shared library the UI imports. It holds `check_llm_status` (raw socket check), `get_available_models` (Ollama `/api/tags` or OpenAI `/v1/models`), `generic_image_request` (picks the payload format from the URL: `/v1/chat/completions` means OpenAI style, anything else means Ollama `/api/generate`), `make_square`, `reveal_in_file_manager`, `add_row_to_excel`, `calculate_days_passed`, and `get_photo_details2` (ExifTool-based, with a hardcoded camera → crop-factor table).
- Claude support is in `photoexperiment.py` too: `claude_image_request`, `check_claude_status`, `get_claude_models`. It uses the `anthropic` SDK and reads credentials from `ANTHROPIC_API_KEY` or an `ant auth login` profile. The default model is `claude-opus-5-5`. Images are downscaled to a 2000 px long edge before upload. Models in `CLAUDE_FALLBACK_MODELS` get server-side refusal fallbacks (`fallbacks="default"`). Don't send `temperature` or a `thinking` config, because current Claude models reject them. `check_llm_status`/`get_available_models` send `"Claude"` to these functions and ignore the IP.
- Gemini support is next to it: `gemini_image_request`, `check_gemini_status`, `get_gemini_models`. It calls the `generateContent` REST API with `requests` (no SDK) and reads the key from `GEMINI_API_KEY` or `GOOGLE_API_KEY`. The default model is `gemini-3.8-flash`. The model list is filtered by `GEMINI_EXCLUDED_MODELS`. Claude and Gemini share `_encode_image_for_cloud`. In the UI, cloud servers are registered in `CLOUD_REQUESTS`.
- `Project365util.py`: an older command-line version of the pipeline (`full_upload_process_output`). It has its own copy of `add_row_to_excel` and `calculate_days_passed`, and its status check hardcodes an Ollama IP while the requests go to the default `localhost` URL. Its `__main__` block doesn't call the pipeline.
- `social.py`: a standalone Facebook Graph API reactions experiment. Nothing else uses it.
- `tst.py` and `inconconvert.py`: throwaway stubs with no real code (despite its name, `inconconvert.py` converts nothing).

`.gitignore` excludes the build output, `.venv/`, `.idea/`, and the bundled ExifTool. Icons aren't ignored, so they can be committed.

## Excel row layout

The row starts at column 3 by default. The default row is `days since 2026-04-11 + 2`, to account for the header rows. Value order: Camera, Lens, FL, EFL, Genre, Date Taken, Date Posted, Day Of Week, Time Posted, Location, Path, Description, then each keyword in its own column. If you change this order, the user's spreadsheet will break. Existing cells in the target row are overwritten without warning.

## Environment and running

- Python virtualenv in `.venv/` (Windows, Python 3.14). Install with `.venv\Scripts\python.exe -m pip install -r requirements.txt`. `pyexiftool` is imported as `exiftool`, and `tkinterdnd2` is optional (it enables drag-and-drop).
- **ExifTool is required at runtime.** `exiftool.exe` and the `exiftool_files/` folder must be in the working directory or on PATH.
- Run: `.venv\Scripts\python.exe Project365UI.py`
- Build the exe: `.venv\Scripts\pyinstaller.exe Project365UI.spec`. This produces a one-file console exe in `dist/` with the `PROJECT365.ico` icon. ExifTool is not bundled; ship it alongside the exe.
- There are no tests or linters.

## Conventions and gotchas

- Port numbers are duplicated in three places: `LLM_SERVERS` in the UI, plus the `port_map` dicts in both `check_llm_status` and `get_available_models`. Keep all three in sync.
- Changing the IP field triggers a status check, which is debounced by 500 ms. The IP field is disabled for cloud servers (Claude, Gemini). Switching servers clears the model list.
- The backup is made by `add_row_to_excel`. A second run on the same day overwrites that day's backup. If the selected log file is itself named `<stem>_<today>.xlsx`, source and backup are the same path, so the copy fails and nothing is written.
- `get_photo_details2` returns `'N/A'` for missing EXIF values. `_run_process` then fails on `float()` or `strptime()`, after the LLM requests have already run, and no row is written.
- EFL comes from `get_equivalent_focal_length`, in this order: the `crop_factors` table (exact match on `EXIF:Model`), the photo's `FocalLengthIn35mmFormat` tag, `PHONE_LENSES` (Galaxy phones, matched by model prefix and nearest lens), then FL unchanged. Phones have several lenses, so don't give them a single crop factor.
- LLM request functions return `None` on failure and print the reason to the console, not the GUI log.
- The code contains many commented-out older versions of functions. Leave them unless asked to clean up.
- Recent commits use a numbered-list style ("1. Added ... 2. Fixed ...").
