# Orchestrate

Orchestrate is a personal AI workflow workspace for comparing models, routing requests, and running short agent workflows with human approval. The dashboard opens in Demo mode with sample benchmark and workflow data.

## Run locally

Use Node.js 22 and Python 3.12. Start the dashboard in one PowerShell window.

```powershell
cd frontend
npm ci
npm run dev
```

Open [the dashboard](http://127.0.0.1:3000). Start the FastAPI backend in another PowerShell window.

```powershell
cd backend
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

## Live mode

Apply the SQL files in [`backend/migrations`](backend/migrations) in numeric order to your Supabase project. Use the local setup prompt to configure backend credentials and generate a Fernet key.

```powershell
& .\.venv\Scripts\python.exe setup_integrations.py --configure
& .\.venv\Scripts\python.exe setup_integrations.py --check-supabase
& .\.venv\Scripts\python.exe setup_integrations.py --create-app-user
```

Copy [`frontend/.env.example`](frontend/.env.example) to `frontend/.env.local` and fill in the project URL and publishable key. Restart the frontend. Switch to Live, sign in under Credentials, and save your model provider key there. Keep secret keys in the backend configuration or the encrypted vault.
