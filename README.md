# InsightAI — AI Document Intelligence Web App

A full-stack document assistant that lets a user upload PDF, DOCX and TXT files, extract their text, generate AI summaries, and ask questions grounded in a selected document.

**Live Website:** https://insight-ai-one-blush.vercel.app  
**GitHub:** https://github.com/shahid-maker-blip/InsightAI

## Features
- Responsive document workspace dashboard
- PDF, DOCX and TXT upload and text extraction
- SQLite persistence for document metadata, extracted text, summaries and chat messages
- AI document summarization
- Document-based question answering
- Search, view, export extracted document text, delete and refresh document library
- Saved summaries in the left sidebar, with open and delete controls
- Export saved summaries to TXT, DOCX, and PDF
- Save AI question-and-answer responses as reusable summaries
- AI through the Groq API (GPT-OSS 120B), any OpenAI-compatible API, or local Ollama
- FastAPI REST endpoints and interactive API documentation

## Technology
- Frontend: HTML, CSS, JavaScript
- Backend: Python, FastAPI, SQLAlchemy, Uvicorn
- AI: Groq API with the GPT-OSS 120B model (OpenAI-compatible API); Ollama supported for local use
- Database: PostgreSQL on Neon (live); SQLite for local development
- Document processing: pypdf, python-docx and ReportLab
- Hosting: Vercel

## Requirements
- Python 3.10+
- For the default local AI option: install Ollama and download a model, e.g. `ollama pull qwen2.5:3b`
- Alternatively, an OpenAI API key can be configured (API usage may incur charges).


## Screenshots

### Dashboard
![InsightAI Dashboard](screenshots/dashboard.webp)

### Analysis Results
![InsightAI Results](screenshots/result.webp)


## Run on Windows (PowerShell)
1. Extract the ZIP and open the project folder in VS Code.
2. Create and activate a virtual environment:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   If PowerShell blocks activation, use:
   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   .\.venv\Scripts\Activate.ps1
   ```
3. Install dependencies:
   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env`.
5. Start Ollama and download the model:
   ```powershell
   ollama pull qwen2.5:3b
   ```
6. Start the web server:
   ```powershell
   uvicorn app.main:app --reload
   ```
7. Open http://127.0.0.1:8000

API documentation: http://127.0.0.1:8000/docs

## Use OpenAI instead
Edit `.env`:
```env
AI_PROVIDER=openai
OPENAI_API_KEY=your_real_key
OPENAI_MODEL=gpt-4o-mini
```
Restart the server. Never commit `.env` or expose your API key in frontend code.

## Project structure
```text
InsightAI_Web_App/
├── app/
│   └── main.py
├── static/
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── data/                 # created automatically; database and uploads
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## Important production notes
This is a complete runnable portfolio project intended for local development and demonstration. Before public deployment, add authentication, per-user access controls, upload scanning, file-size enforcement at the server/proxy, rate limiting, HTTPS, backups, and stricter CORS settings. Uploaded documents are stored locally and sent to the configured AI provider as prompt context when AI features are used. Do not upload confidential documents.
