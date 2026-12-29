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

## Testing

The backend suite passed all 27 tests. It covers workflow validation and execution, model routing and fallback, budgets and timeouts, approvals, telemetry, and credential handling. The two Playwright dashboard tests passed in Chrome.

Additional browser and API checks verified these flows:

| Check | Result |
| --- | --- |
| Demo benchmark | Added and removed an evaluation case and refreshed the sample model comparison. |
| Workflow approvals | A run paused for approval. Rejecting cancelled the run. Approving displayed sample output and token counts. A low-risk demo run completed without an approval step. |
| Routing budget | The workflow was blocked when every candidate exceeded the configured budget. |
| Signed-out access | The dashboard blocked Live execution and credential saving. The backend returned HTTP 401 for a signed-out vault write. |
| Live sign-in | A dedicated Supabase test account signed into the dashboard. The protected backend accepted its session. |

The demo model outputs and token counts are simulated. A live Gemini baseline versus shorter-prompt token comparison is still pending.

Run the backend suite from the repository root:

```powershell
cd backend
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

In a separate shell, run the browser suite from the repository root with Chrome installed and the frontend server stopped:

```powershell
cd frontend
npm run build
npm test
```
