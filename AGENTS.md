# Agent Instructions

## Python environment

Use the project virtual environment for Python commands. Do not probe or install system-level Python dependencies first.

On Windows/PowerShell, prefer:

```powershell
.\.venv\Scripts\python.exe -m compileall -q main.py src
.\.venv\Scripts\python.exe -c "import main; print('import ok')"
.\.venv\Scripts\python.exe -m pytest -q
```

If a package is missing in `.venv`, report that the project virtual environment is missing the dependency. Do not treat the system Python result as authoritative for this project.


## Compatibility and state

- Use Starlette directly and minimize runtime dependencies.
  Explain new dependencies and keep test tools out of production.
- The primary slideshow must work with JavaScript disabled. Render each slide,
  links and automatic advance in HTML. Keep scripts small and targeted. Preserve iphone-inline-video for iPad and
  iPhone running iOS < 10. It can be necessary for inline playback and autoplay.
  Basic navigation and slide timing must work independently of scripts.
- Keep / usable on iPad 2 and old TV browsers. Preserve server-rendered HTML,
  timed meta refresh, ordinary links, byte ranges, old.css and the iOS inline video fallback.
  Keep modern UI optional. Check /go, /admin, sound, counters and per-device cookies.
- Syncthing auto-pause is critical for the shared media folder. Preserve
  API calls and use HTTPX. Test writes against an isolated HTTP server.
- One process owns queues and watchdogs. Keep prefetch bounded. Avoid per-slide
  full scans and writes of unchanged settings. Keep uploaded_raw and hidden
  folders out of the index. Test disk absence and recovery.
- Never run conversion or tests against the real gallery. tests/conftest.py
  isolates MEDIA_DIR and PISHOW_STORAGE_DIR. Preserve storage pickle compatibility.
  Treat .env, storage and synced media as user data. Do not log secret values.

## Dependencies and release

- The webOS app version is set in `webos/appinfo.json`. The Python server has
  its own version. Keep the TV app on major version 0 before its first public
  release. A major bump requires an explicit release decision. Bump the minor
  version for substantial changes in app behavior or logic. Use a patch bump
  for bug fixes. Change versions when preparing a release or when requested.
  Local builds, installs and individual commits can reuse the current version.
- Build TV packages without installing them using
  `./update-webos.ps1 -BuildOnly`. Package output belongs in `dist/webos/`.
  Keep generated IPKs out of Git and out of the app source directory.

- For an authorized LG TV app update on this Windows workstation, run
  `./update-webos.ps1`. The webOS CLI device named `lg` and its key are
  configured outside the repository. Never commit device keys or passphrases.

- Use uv sync --locked. Edit pyproject.toml, run uv lock, then regenerate with
  uv export --locked --no-dev --no-hashes --no-emit-project -o requirements.txt
  and commit both dependency files and uv.lock. Keep Linux uvloop and httptools.
- Run pytest, compileall and .venv/Scripts/ruff.exe check main.py run.py src tests.
  Where possible test legacy playback on actual devices after changes.
- See README.MD for deployment. Use Git Bash and the local srv remote as the
  service user. Keep credentials out of Git. Never bypass SSH host verification.
  Use bash deploy.sh --check for isolated ARM testing. Only run --apply for
  an authorized release from committed main. Verify /health and systemd.
  Do not push directly to srv/main. That checkout can update live on push.
