# CivicBridge — Three-service version

This project separates the original Streamlit prototype into three independently deployable services:

1. `frontend/` — static user-facing HTML/CSS/JavaScript site.
2. `backend/` — FastAPI REST API and SQLite database.
3. `admin/` — separate static admin dashboard.

## Run locally

### 1) Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export SECRET_KEY='replace-with-a-long-random-secret'
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```
API health: http://localhost:8000/  | API docs: http://localhost:8000/docs

### 2) Frontend
Open `frontend/index.html` with VS Code Live Server. The default API address is `http://localhost:8000`.

### 3) Admin
Open `admin/index.html` with Live Server. Register a normal user in the frontend first, then promote that email from the backend folder:
```bash
python admin_tools.py your-email@example.com
```
The frontend/admin pages share browser localStorage when served from the same origin. For separate local ports/domains, sign in separately on the admin page.

## Deploy as three Render services

Create three separate services from the same GitHub repository:

### Backend — Web Service
- Root Directory: `backend`
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Environment variables: `SECRET_KEY` (long random value), `CORS_ORIGINS` (comma-separated exact frontend and admin URLs), `DATABASE_PATH` (optional path on a persistent disk, e.g. `/var/data/civicbridge.db`).
- Attach a Render persistent disk and set `DATABASE_PATH=/var/data/civicbridge.db` if you need data to survive redeploys/restarts. Without persistent storage, SQLite data may be lost.

### Frontend — Static Site
- Root Directory: `frontend`
- Build Command: leave empty
- Publish Directory: `.`
- After deployment, set the API base URL in browser storage before first use by opening developer console and running: `localStorage.setItem('CB_API','https://YOUR-BACKEND.onrender.com')` then refresh. (A later refinement can bake this URL into app.js.)

### Admin — Static Site
- Root Directory: `admin`
- Build Command: leave empty
- Publish Directory: `.`
- The admin page uses the same API base setting: `localStorage.setItem('CB_API','https://YOUR-BACKEND.onrender.com')`.

## Important notes
- Do not delete the old Streamlit Render service until all three new services have been tested.
- Promote the admin account against the deployed database. Running `admin_tools.py` on your Mac changes only the local SQLite file, not Render's database. For a first setup, run the script in the backend environment where the persistent database is mounted, or use a one-time secure admin bootstrap procedure.
- The original Gemini helper is represented here by its transparent rule-based fallback. Gemini API integration can be added to the FastAPI endpoint after deployment secrets are configured.
- This is an academic prototype, not a production-hardened service. Before public use, add stronger token/session handling, rate limiting, CSRF protections where relevant, server-side validation, moderation, backups, and secure admin provisioning.
