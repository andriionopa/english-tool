# English Tool

English Tool is a command-line utility that turns a YouTube video into a structured Markdown learning note.

It fetches video metadata and transcripts, sends the source material to an OpenAI-compatible chat model, and saves a clean Markdown document with sections, tables, examples, key takeaways, and a source footer. It can also fall back to local Whisper transcription when YouTube captions are unavailable or too noisy.

## Features

- Extracts YouTube metadata with `yt-dlp`
- Fetches YouTube transcripts with language fallback
- Supports local Whisper transcription
- Works with OpenAI or an OpenAI-compatible gateway
- Generates dense Markdown notes from long transcripts
- Saves output to a configurable directory
- Supports model discovery through `--list-models`

## Tech Stack

- Python 3.10+
- yt-dlp
- youtube-transcript-api
- OpenAI Python SDK
- python-dotenv
- openai-whisper

## Installation

```bash
git clone git@github.com:andriionopa/english-tool.git
cd english-tool
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Configuration

Create a local `.env` file and keep it private.

```bash
cp .env.example .env
```

Required for OpenAI:

```env
OPENAI_API_KEY=replace_with_openai_api_key
OPENAI_MODEL=gpt-4o
```

Optional for local or custom OpenAI-compatible gateways:

```env
OPENAI_BASE_URL=http://127.0.0.1:11434/v1
OPENAI_MODEL=your-model-name
```

## Usage

Convert a YouTube video using captions:

```bash
python yt2md.py "https://www.youtube.com/watch?v=VIDEO_ID" --lang en
```

Save notes to a custom directory:

```bash
python yt2md.py "https://youtu.be/VIDEO_ID" --out ./output
```

Use a specific model:

```bash
python yt2md.py "https://youtu.be/VIDEO_ID" --model gpt-4o-mini
```

Use a custom API base URL:

```bash
python yt2md.py "https://youtu.be/VIDEO_ID" --base-url http://127.0.0.1:11434/v1 --model local-model
```

List models available from the configured endpoint:

```bash
python yt2md.py --list-models
```

Use local Whisper transcription:

```bash
python yt2md.py "https://youtu.be/VIDEO_ID" --whisper --whisper-model small
```

## Output

By default, generated Markdown files are written to `./notes`. That folder is ignored by Git because it contains local generated notes.

The generated note includes:

- English title
- Executive summary
- Detailed thematic sections
- Grammar, vocabulary, comparison, or concept tables when useful
- Examples and translations when relevant
- Key takeaways
- Source URL and upload date

## Language Codes

Use `--lang` to request a preferred transcript language. Common aliases are normalized:

- `ua` to `uk`
- `cn` to `zh`
- `jp` to `ja`
- `kr` to `ko`
- `br` to `pt`
- `cz` to `cs`

## Security Notes

- Do not commit `.env`, generated notes, transcripts, logs, or virtual environments.
- Treat `OPENAI_API_KEY` and custom gateway keys as secrets.
- Rotate the key if it was committed or shared anywhere.

## Validation

```bash
python3 -m py_compile yt2md.py
gitleaks detect --source . --no-banner
```

## License

No license file is currently included. Add a license before distributing or accepting external contributions.
