# GPT Archive — ChatGPT Export Viewer v4.1

Your AI conversations, your data, your control. A local-first Python web application with a ChatGPT-inspired interface, graphite / cyan / violet colors, and light, dark and system themes. Explore one or more ChatGPT export ZIPs, organize knowledge and optionally use a local AI model.

**No OpenAI API key • No hosted backend • Optional encrypted SQLite vault • Optional Ollama**

## Why this project?

ChatGPT is used for learning, coding, research, brainstorming and everyday work. Over time, your conversations become a valuable personal knowledge archive.

OpenAI allows you to download a copy of your ChatGPT data, but navigating a large export ZIP manually can be difficult. This project makes that archive easier to explore without uploading it to a third-party service.

Exporting your data is useful for:

- Keeping a personal backup of important conversations.
- Finding old prompts, answers, ideas and code.
- Reviewing your chat history and usage activity.
- Finding images, documents and other files included in the export.
- Preserving available information before deleting chats or closing an account.

## How to download your ChatGPT data

1. Sign in to [ChatGPT](https://chatgpt.com/).
2. Open your profile menu and select **Settings**.
3. Go to **Data Controls**.
4. Under **Export Data**, select **Export** and confirm the request.
5. When your export is ready, open the notification from OpenAI and download the ZIP file.
6. Keep the original ZIP file. You do not need to extract it to use this application.

> The export may take up to 7 days to arrive. The download link expires 24 hours after you receive it. Export availability depends on your account and workspace type.

Alternatively, you can request your data through the [OpenAI Privacy Portal](https://privacy.openai.com/).

Official guide: [Exporting your ChatGPT history and data](https://help.openai.com/en/articles/7260999-exporting-your-chatgpt-history-and-data).

## Features

| Area | Included |
| --- | --- |
| Conversation reader | Markdown, syntax-highlighted code, copy buttons, inline matched images, tables, common LaTeX math, message timeline, branch tree and comparison, safe reconstructed diagrams and raw-source toggle |
| Organization | Project/folder labels and grouped history, tags, message bookmarks, personal notes, rule-based categories, exact-content duplicate detection |
| Search | Literal and SQLite FTS word search, date, model, project, tag, category, bookmarks and active/all-branch filters |
| Analytics | Real archive counts, monthly activity, categories, model counts, approximate token volume, common words, longest chats, daily heatmap and topic co-occurrence graph |
| Local AI | Optional Ollama embedding search, conversation summaries, category suggestions and archive Q&A with linked source chats; keyword retrieval without AI |
| Files | Image/text previews, .dat signature detection, original filename recovery, individual and bulk downloads |
| Backups | Multiple ZIPs, incremental imports, conversation-ID and ZIP-hash deduplication, snapshot comparison |
| Export | Markdown, PDF, HTML, CSV and JSON for the selected conversation branch |
| Security | Loopback-only server, session token, escaped Markdown, allowlisted static graphics, possible sensitive-data matches, optional encrypted SQLite persistence |

## Getting started

Requirements: Python 3.10+ and a modern browser. Download this repository or clone it with its GitHub URL. Open a terminal inside the folder containing `viewer.py`.

```bash
python -m venv .venv
```

Activate the environment:

- Windows PowerShell: `.venv\Scripts\Activate.ps1`
- macOS / Linux: `source .venv/bin/activate`

```bash
python -m pip install -r requirements.txt
python viewer.py
```

The browser opens automatically. If it does not, copy the full local URL printed by Python (including the session token). Select or drag in one or more original ChatGPT export ZIPs. To add another backup, use **Import another ZIP**. No ZIP extraction is needed.

You can also pass ZIP paths directly to avoid making a temporary copy:

```bash
python viewer.py export1.zip export2.zip
```

Use `--port 8766` if the default port is busy, or `--no-browser` to launch manually. Stop with Ctrl+C.

## Save your archive and annotations permanently

By default, the search index and annotations are session-only. For persistent storage:

```bash
python viewer.py --vault archive.sqlite
```

Enter a strong password at the terminal prompt. The vault stores encrypted ZIP chunks, source names and annotations with Fernet authenticated encryption and an scrypt-derived key. SQLite search tables are rebuilt in memory when opened. Restart with the same vault path and password to restore your archive. There is no password recovery mechanism. File sizes, counts and hashed identifiers are not encrypted. Use operating-system full-disk encryption for broader protection.

The app still needs readable ZIPs while running: browser imports and vault restores use temporary plaintext working files, removed on normal shutdown. Crashes or forced termination may leave temporary copies. Original ZIPs and downloaded exports remain unencrypted unless you protect them separately. Do not expose the loopback server to other users or the internet. Never commit export data, vault files or private screenshots to GitHub.

## Optional local AI with Ollama

1. Install [Ollama](https://ollama.com/download).
2. Follow the [local-only mode instructions](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features): set `OLLAMA_NO_CLOUD=1` for the Ollama server (or set `disable_ollama_cloud` to `true` in its server.json), then restart it.
3. Download local models appropriate for your hardware. Example commands:

```bash
ollama pull llama3.2
ollama pull nomic-embed-text
```

4. Start Ollama if it is not already running. In **Knowledge & AI**, enter `llama3.2` for the chat model and `nomic-embed-text` for embeddings. Use Search for semantic matches, Ask archive for Q&A, or choose a chat and its summarize/category actions. Review and save category suggestions if useful.

Ollama is optional; without it, keyword-ranked retrieval and automatic keyword-based categorization work locally. The app only calls `127.0.0.1:11434` and rejects explicitly remote models; configure Ollama itself for local-only mode before using private data. Model downloads require internet access and enough disk/RAM. AI answers can be inaccurate. The archive excerpts sent to the selected local model may be truncated. Embeddings are cached in memory and limited to 5,000 chunks per import set.

API references: [Ollama embeddings](https://docs.ollama.com/api/embed) and [Ollama chat](https://docs.ollama.com/api/chat).

## How imports and analytics work

- Exact ZIP duplicates are skipped using SHA-256. Conversation IDs deduplicate history across imports; the most recently updated version wins (later import breaks ties). All original snapshots are retained for comparison. Divergent versions are not merged node by node.
- Files remain grouped by original snapshot and may repeat between backups. Bulk downloads use numbered, recovered basenames to avoid collisions. The original export remains unchanged.
- Projects are user-created folder labels, not reconstructed native ChatGPT Projects. Bookmarks identify message nodes; tags and notes are per conversation.
- Model counts depend on export metadata. Token volume is a rough character-count estimate, not actual billing. Categories and keyword graphs are heuristic. The sensitive-data scan reports possible matches in visible message text, not a comprehensive security audit. Exact-content duplicates are separate from conversation-ID deduplication.
- An active branch follows the saved current node; all-branches mode counts each visible message node once. The viewer omits hidden/internal messages from chat analytics but original raw files remain available.

## Smart content renderer (v4.1)

The conversation reader can reconstruct supported standalone SVG diagrams, including simple nested repetitions and numeric coordinate expressions, and a restricted set of layout and HTML elements. It also displays basic Mermaid directed flowcharts offline. Each diagram provides a **Raw source** expander; every message has a **Raw source / Rendered view** toggle. Ordinary fenced code remains code. Unsupported content falls back to escaped source rather than executing it.

No extra packages, network services, or AI models are required for this feature. Archived scripts, event handlers, external SVG references and arbitrary expressions are not executed. Rendering uses a bounded allowlist and is not a full ChatGPT component runtime or full Mermaid implementation. Live widgets, complex Mermaid diagrams, custom styling, interactive controls and some inline or malformed markup cannot be reproduced; standalone supported blocks render best. Existing PDF and HTML exports still use simplified layouts. The original archive is unchanged.

## Project structure

```text
gpt_archive/
├── viewer.py          # ZIP parser, branch and file services, launcher
├── viewer.html        # ChatGPT-inspired responsive interface
├── archive_plus.py    # Library, encrypted vault, analytics, retrieval
├── render_plus.py     # Markdown, math, highlighting, export formats
├── smart_render.py    # Bounded static diagram and HTML reconstruction
├── server_plus.py     # Local API and integration
├── requirements.txt
├── test_viewer.py
├── test_plus.py
├── test_smart_render.py
├── .gitignore
└── README.md
```

## Tests and limitations

```bash
python -m unittest -v
```

Fourteen synthetic regression tests cover file detection, branches, multi-import deduplication, snapshot comparison, annotations, search, encrypted storage, Markdown, export generation and mocked semantic retrieval. HTTP endpoints and selected browser interactions were exercised with sample data; direct browser navigation was blocked in the development environment, so UI interaction testing used an injected test-only network bridge. Real Ollama inference and a real user export were not tested. Six additional tests in v4.1 cover the supplied nested SVG example, basic Mermaid, safe HTML, source preservation, limits and rejected unsafe content.

LaTeX rendering uses Matplotlib mathtext (a subset of LaTeX); unsupported equations fall back to source text. PDF and HTML conversation exports are simplified text layouts rather than exact visual reproductions; PDF support for all Unicode scripts is not guaranteed. Inline previews require matching attachment IDs and supported image formats. ZIP imports have a 20 GiB limit per upload and large exports can consume significant memory, disk space and CPU. The SQLite vault does not make parsing fully streaming. Keep your original ZIPs as backups.

## Contributing

Issues, feature requests and pull requests are welcome. Include synthetic fixtures instead of real private ChatGPT exports when reporting bugs.

## Disclaimer

Independent community project, not affiliated with or endorsed by OpenAI. ChatGPT export formats may change over time. Use at your own discretion.
