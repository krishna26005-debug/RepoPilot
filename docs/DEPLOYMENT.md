# Deployment

**Status: deployed** on Streamlit Community Cloud at https://repopilot-demo.streamlit.app/ (public read-only mode, Python 3.11, secret `REPOPILOT_MODE = "public"`). Checked on 2026-12-04: all 5 pages load by direct link with the "Public demo · read-only" badge, no execution controls and no app errors. The first deploy started without the secret and ran in local mode (no Docker there, so runs could not execute, but run controls were visible). Setting the secret and rebooting fixed it, so always check the badge after a deploy.

## What gets deployed

Only the **public read-only demo**: the Streamlit dashboard with `REPOPILOT_MODE=public`.

- It shows the 32 recorded runs in `reports/runs/` and the benchmark results in `reports/results/latest.json`.
- It executes nothing, calls no model and needs no secrets.
- Test execution needs Docker and is local-only.

## Verified locally (2026-12-04)

```powershell
docker build -t repopilot-demo:local .
docker run -d --name rp-demo -p 8502:8501 --read-only --tmpfs /tmp --tmpfs /home/app:uid=10002,gid=10002 --cap-drop ALL repopilot-demo:local
# http://localhost:8502  -> health 200, runs as uid 10002, REPOPILOT_MODE=public,
# all four pages rendered with no page errors (Playwright), "Public demo: execution is disabled" banner shown
docker rm -f rp-demo
```

## Option A: Hugging Face Spaces (Docker)

1. Create a Space, choose **Docker** SDK, and leave it public.
2. Push this repository to the Space's git remote. Add this front matter at the top of the Space's README (Spaces reads it):
   ```yaml
   ---
   title: RepoPilot
   sdk: docker
   app_port: 8501
   ---
   ```
3. No secrets are needed. The image already sets `REPOPILOT_MODE=public`.

## Option B: Streamlit Community Cloud

1. Push the repository to GitHub.
2. New app: main file `app/app.py`, Python 3.11. `requirements.txt` installs the package with `-e .`.
3. In **Advanced settings → Secrets**, add `REPOPILOT_MODE = "public"`. Root-level secrets are exposed as environment variables. This is **required**: without it the app starts in local mode, which shows execution controls (runs would then fail, because there is no Docker or prepared repositories on the host).
4. Open the app and check that the sidebar badge reads "Public demo · read-only".

## Option C: any container host (Render, Fly.io, Cloud Run, …)

Use the root `Dockerfile`. It honours `$PORT`. Keep `REPOPILOT_MODE=public`. A read-only root filesystem works with a tmpfs on `/tmp` and `/home/app`.

## Do not

- Do not deploy local mode to the internet. It can start Docker containers on the host.
- Do not add model API keys to the public demo. It never calls a model, and it must not create unlimited paid usage.

## After deploying

Record the URL in `README.md` only after you have opened it and checked the Overview, Issue Investigation, Benchmark and Methodology pages.
