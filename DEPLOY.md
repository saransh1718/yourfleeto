# YourFleetAI v2 — Free Deployment Guide (Supabase + Render + Vercel)

Deploy the entire app **for free forever**. No credit card required.

## Overview

| Piece | Host | Cost | Notes |
|---|---|---|---|
| Frontend (React) | Vercel | Free | Unlimited bandwidth |
| Backend (FastAPI) | Render | Free | Sleeps after 15 min idle · ~30s cold start |
| Database (Postgres) | **Supabase** | Free | 500MB storage · always-on |

Total time: ~30-45 minutes for first-time setup.

---

## Step 1 — Supabase (free Postgres database)

1. Go to **https://supabase.com** and sign up (GitHub login, no credit card)
2. Click **"New Project"**:
   - Name: `yourfleetai`
   - Database password: **set a strong password and save it** — you'll need it
   - Region: pick closest to your users (e.g. Mumbai / Singapore)
   - Plan: **Free**
3. Wait 2 min for the project to provision
4. Once ready, go to **Project Settings → Database → Connection string**
5. Choose **Transaction pooler** (recommended for serverless / free plans)
6. Copy the URI — it looks like:
   ```
   postgresql://postgres.abcdefgh:PASSWORD@aws-0-ap-south-1.pooler.supabase.com:6543/postgres
   ```
   Replace `PASSWORD` with the actual password you set.

**Note:** The app auto-creates all tables on first startup via `schema.sql` — you don't need to manually run any SQL.

Save this connection string — you'll paste it into Render.

---

## Step 2 — Backend on Render (free)

1. Push your code to GitHub if you haven't already (repo: `saransh1718/yourfleeto`)
2. Go to **https://render.com** → sign up with GitHub (no credit card)
3. Click **New +** → **Web Service** → connect the `yourfleeto` repo
4. Fill in the settings:
   - **Name**: `yourfleeto-backend`
   - **Root Directory**: `backend`
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
     *(The `--extra-index-url` line at the top of requirements.txt automatically pulls the Emergent LLM library — no manual setup needed)*
   - **Start Command**: `uvicorn server:app --host 0.0.0.0 --port $PORT`
   - **Plan**: **Free**
5. Add **Environment Variables** (click "Advanced"):
   ```
   DATABASE_URL      = <the Supabase Postgres URI from Step 1>
   JWT_SECRET        = <any long random string, e.g. from https://1password.com/password-generator>
   EMERGENT_LLM_KEY  = <your Emergent Universal LLM key — request it from Emergent support or paste the one you already have>
   CORS_ORIGINS      = *
   PYTHON_VERSION    = 3.11
   ```
   *(You'll tighten `CORS_ORIGINS` in Step 4)*
6. Click **Create Web Service** → wait 3-5 min for build
7. Once deployed, copy your backend URL — it looks like `https://yourfleeto-backend.onrender.com`

**Test it**: open `https://yourfleeto-backend.onrender.com/api/health` in a browser — you should see `{"ok":true,"database":true}`.

The backend auto-runs `schema.sql` on first start and seeds demo data (`demo@yourfleetai.com` / `Demo@123`).

---

## Step 3 — Frontend on Vercel (free)

1. Go to **https://vercel.com** → sign up with GitHub (no credit card)
2. Click **Add New → Project** → import the `yourfleeto` repo
3. Fill in the settings:
   - **Framework Preset**: Create React App (auto-detected)
   - **Root Directory**: `frontend`
   - **Build Command**: leave default (`yarn build`)
   - **Output Directory**: leave default (`build`)
4. Add **Environment Variable**:
   ```
   REACT_APP_BACKEND_URL = https://yourfleeto-backend.onrender.com
   ```
   *(Use YOUR Render URL from Step 2)*
5. Click **Deploy** → wait 2-3 min
6. Once live, you'll get a URL like `https://yourfleeto-one.vercel.app`

---

## Step 4 — Tighten CORS (security)

Now that Vercel gave you a URL, go back to Render:

1. Render → your service → **Environment** tab
2. Edit `CORS_ORIGINS`:
   ```
   CORS_ORIGINS = https://yourfleeto-one.vercel.app
   ```
3. Save — Render will auto-restart the backend

---

## Step 5 — Keep backend warm (optional, still free)

Render free tier sleeps the backend after 15 min. First request wakes it up in ~30-50s. To avoid this:

1. Go to **https://uptimerobot.com** → sign up (free)
2. **Add New Monitor** → HTTP(s)
3. URL: `https://yourfleeto-backend.onrender.com/api/health`
4. Interval: 5 minutes
5. Save

Now your backend gets pinged every 5 min and stays awake 24/7. Still totally free.

---

## You're done! 🎉

Your live URL: **https://yourfleeto-one.vercel.app** (or your custom Vercel name)

- Login with `demo@yourfleetai.com` / `Demo@123`
- Public tracking: `https://yourfleeto-one.vercel.app/track/LR-2026-00001`

---

## Verifying data in Supabase

Go to your Supabase project → **Table Editor**. You'll see all 16 tables:
`companies`, `users`, `trucks`, `drivers`, `staff`, `trips`, `fuel`, `maintenance`, `contracts`, `contract_payments`, `fastag`, `compliance`, `customers`, `invoices`, `other_income`, `other_expense`.

Click any table to browse/edit rows directly.

---

## Troubleshooting

**"Failed to fetch" or CORS errors in browser**
→ Check `CORS_ORIGINS` in Render matches your Vercel URL exactly (including https://)
→ After changing env vars in Render, wait 1-2 min for redeploy

**Backend not seeding demo data**
→ Check Render logs for "Seeded demo company" — if missing, verify DATABASE_URL is correct and includes the password

**"connection refused" or SSL errors**
→ Make sure you're using the **Transaction pooler** URI (port `6543`), not the Direct connection (port `5432`)

**First request very slow**
→ That's the Render cold start. Set up UptimeRobot (Step 5) to fix it.

**LLM calls timing out**
→ Render free has no timeout limit on requests (unlike Vercel), so Claude/Gemini calls work fine.

---

## When you outgrow the free tier

- **Supabase**: upgrade to Pro ($25/mo) when you hit 500MB — thousands of trucks fit before that
- **Render**: upgrade to Starter ($7/mo) if you want no sleeping
- **Vercel**: hobby free tier is very generous — you likely never need to upgrade
