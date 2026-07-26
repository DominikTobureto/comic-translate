# Codex CLI

`codex_cli.py` exposes Comic Translate's existing batch pipeline to Codex and
other command-line automation. It creates a hidden Qt session and does not show
the desktop window. On Linux systems without a display server it automatically
uses Qt's offscreen platform.

## Prerequisites

Install the application dependencies as described in the main README. For the
built-in cloud translators, open the regular GUI once and sign in under
`Settings > Account`. The CLI reuses the same securely stored session and
application settings.

Check readiness:

```powershell
uv run codex_cli.py doctor
```

## Inspect input

Index images, PDF files, and comic archives without translating:

```powershell
uv run codex_cli.py inspect "C:\Comics\Chapter 001.pdf"
```

## Translate

Translate an English chapter to Russian and export it as PDF:

```powershell
uv run codex_cli.py translate "C:\Comics\Chapter 001.pdf" `
  --output "C:\Comics\Russian\Chapter 001.pdf" `
  --source English `
  --target Russian `
  --translator Gemini-3.1-Flash-Lite `
  --ocr Default
```

Useful options:

- `--limit N` processes only the first N pages for a test run.
- `--image-input` sends page context when the selected translator supports it.
- `--extra-context TEXT` supplies terminology or character-name guidance.
- `--font "Segoe UI"` selects a rendering font; `auto` is the default.
- `--report PATH` selects the JSON report destination.
- `--overwrite` permits replacing existing export files.

The command returns exit code `0` when every page succeeds, `3` for a partial
batch with skipped pages, and `1` for a fatal error.

## Custom OpenAI-compatible endpoint

Select `Custom`, pass the endpoint and model, and provide the API key through an
environment variable so it is not exposed in the process list:

```powershell
$env:COMIC_TRANSLATE_CUSTOM_API_KEY = "your-provider-key"
uv run codex_cli.py translate "C:\Comics\Chapter 001.pdf" `
  --output "C:\Comics\Russian\Chapter 001.pdf" `
  --translator Custom `
  --custom-api-url "http://127.0.0.1:1234/v1" `
  --custom-model "local-model"
```

The CLI does not save the custom key.
