# Pishow

[Русский](README.ru.md) · [LG webOS app](webos/README.md) · [Android TV](android-tv/README.md)

<img src="src/static/pishow-icon.svg" alt="Pishow icon" width="120">

Turn an old TV or tablet into a photo and video frame. Pishow runs on a computer in your home network and shows media from a folder you choose. The classic slideshow advances automatically with JavaScript disabled. It has been used on an iPad 2 with iOS 9.3.5 and an LG TV with webOS 3.0.

## Quick start from a release

1. Install and start [Docker Desktop](https://www.docker.com/products/docker-desktop/) on Windows or macOS. On Linux PCs and boards such as a Raspberry Pi with a **64-bit OS**, use [Docker Engine with Compose 2.24+](https://docs.docker.com/compose/install/).
2. Download `PiShow-server.zip` from [GitHub Releases](https://github.com/nikmedoed/pishow/releases) and extract it. Put a few photos and videos in the included `gallery` folder.
3. On Windows, double-click **Start PiShow.cmd**. On Linux or macOS, open a terminal in the extracted `PiShow` folder and run:

   ```sh
   docker compose up -d --wait
   ```

4. Open [the admin page](http://localhost:7777/admin) on the same computer. On your TV or tablet, visit `http://COMPUTER_IP:7777/` in the browser. The Windows launcher prints the local address. You can also [install the LG webOS app](webos/README.md).

Keep the server on a trusted home network. Its admin page has no password. If the address opens on the computer but fails on the TV, check that both devices are on the same network and that your firewall allows TCP port 7777 on the private network.

- To update, wait for conversions to finish, replace `compose.yaml` in the same folder with the file from the new release, then repeat step 3. Keep `gallery` and the Docker volume `pishow_state`, which holds settings and queues. To stop the server, run `docker compose stop`.
- To use an existing local folder or a different port, create a `.env` next to `compose.yaml` with `PISHOW_GALLERY=/path/to/photos` or `PISHOW_PORT=8001`. On Windows use a path like `D:/Photos`. On Linux the container runs as UID/GID 1000 and needs write access to the gallery for uploads and conversion.
- The Windows launcher checks for changes to the gallery every five seconds so files copied from Windows appear in the slideshow. If you run Compose directly on Docker Desktop and new files do not appear, set `PISHOW_MEDIA_POLL_INTERVAL_SECONDS=5` in `.env` and run Compose again.
- Put optional server settings in `pishow.env`. To connect to external Syncthing or MPD, use an address reachable from the container. For host services, use the host's LAN address or, on Docker Desktop, `host.docker.internal`. Local MPD process inspection requires the native setup below.

The release workflow checks and builds the server on x86-64 and ARM64 and builds the TV IPK. Pushing a version tag such as `vX.Y.Z` publishes the server image to GitHub Container Registry and attaches the ZIP and IPK to the GitHub release. For the first release, set the GHCR package visibility to **Public** so Docker can download it without signing in.

## Install from source

1. Install Python 3.10 or newer, uv, FFmpeg (including ffprobe), and the MediaInfo library (libmediainfo on Linux).
2. Clone the repository and install the locked dependencies:

   ```sh
   git clone https://github.com/nikmedoed/pishow.git
   cd pishow
   uv sync --locked
   cp example.env .env
   ```

   In PowerShell, use `Copy-Item example.env .env` for the last command.
3. Set `MEDIA_DIR` in `.env` to an existing folder with your photos and videos. If it lives on a removable disk, use a subfolder so Pishow can tell whether the disk is mounted. Keep the writable `storage/` directory outside the synced media folder.
4. Run `./.venv/bin/python run.py` on Linux or `.\.venv\Scripts\python.exe run.py` on Windows.
5. Open `http://SERVER_IP:8000/` on your TV or tablet, replacing `SERVER_IP` with the local address of the computer running Pishow. Use `http://localhost:8000/` on that computer.

Keep Pishow on a trusted local network. The admin page has no login.

| Page | What you can do |
| --- | --- |
| `/` | Watch the slideshow. |
| `/go` | Set the photo duration, choose folders, show photos only, or change playback and sound options for this device. |
| `/admin` | Upload media, manage devices and adjust their settings remotely. |
| `/health` | Check whether the HTTP server is ready, including while the media disk is disconnected. |

Each device has its own settings and playback queue. For older screens, start with JPEG or PNG pictures close to the screen resolution and MP4 video encoded as H.264 with AAC audio. For older iPhones and iPads, Pishow uses [iphone-inline-video](https://github.com/fregante/iphone-inline-video) to help with inline playback and autoplay.

## Add media and music

- Upload files from `/admin` or place originals in `uploaded_raw/` inside the media folder for automatic conversion. Failed originals stay there with a `.pishow-error.txt` report. Name collisions get a numeric suffix.
- For a Syncthing-managed library, set `SYNCTHING_AUTO_PAUSE=true`, `SYNCTHING_API_URL`, `SYNCTHING_FOLDER_ID` and `SYNCTHING_API_KEY` in your private `.env`. Pishow resumes the folder after conversion if it paused it. Let the conversion finish before shutting down.
- To add background music in a supported browser, enable **JavaScript (seamless slideshow)** and **Music (MPD stream)** in `/go`. Tap the screen if the browser blocks autoplay. Video sound and background music have separate controls. On iOS below 10, use the classic slideshow.

The app uses the shared MPD queue. Configure the control connection with `MPD_HOST` and `MPD_PORT` (defaults: `127.0.0.1:6600`). The browser plays `/stream.mp3` on the Pishow host at port 8000 by default. Set `MPD_STREAM_URL` for a different stream. An HTTPS page needs an HTTPS stream. On Linux, Pishow can pause local MPD after a minute without listeners when its only output is HTTP. If you set a custom stream URL, also set `MPD_STREAM_PORT` to the local HTTP output port to enable this check.

## Run on a Linux server

Use a dedicated service account and one worker to keep queue and conversion state consistent. Protect `.env` with `chmod 600 .env`. For a production checkout, create its environment with:

```sh
uv venv venv --python 3.13
uv pip install --python venv/bin/python -r requirements.txt
```

Save this example as `/etc/systemd/system/pishow.service` and replace the account and paths:

```ini
[Unit]
Description=Pishow Slideshow
After=network.target

[Service]
User=youruser
WorkingDirectory=/home/youruser/pishow
ExecStart=/home/youruser/pishow/venv/bin/uvicorn main:app --host 0.0.0.0 --port 7777 --loop uvloop --http httptools --no-access-log
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Run `sudo systemctl daemon-reload` and `sudo systemctl enable --now pishow.service`. Open port 7777 on your local network.

### Update an existing Linux installation

In Bash (Git Bash on Windows), configure a local Git remote named `srv` pointing to `ssh://user@host/absolute/path/to/pishow` under the service account. Verify the SSH host key before connecting. The board needs uv, tar, flock, curl, Git, a clean `main` checkout and passwordless permission for `systemctl restart pishow.service` only. The health probe uses port 7777 unless you set `PISHOW_PORT` in the remote shell.

```sh
bash deploy.sh --check
# Commit the tested changes on local main before applying.
bash deploy.sh --apply
```

Check mode runs tests in a temporary directory on the board. Apply mode tests the candidate commit, checks for active conversions, fast-forwards the checkout, updates the environment, restarts the service and checks `/health`. Use the script for releases and keep direct pushes away from `srv/main`. Wait for uploads and conversions to finish before applying. Back up `.env` and `storage/` before migrations.

If a deployment fails after updating the checkout, check `journalctl -u pishow.service -n 80` on the board. To roll back, revert the affected commits on local `main` and deploy the resulting commit. Older server versions can read existing queue snapshots and may replay some slides after a downgrade.

## Repository layout

- `src/` contains the server, web pages and media processing code.
- `webos/` contains the [LG TV client](webos/README.md).
- `tests/` contains isolated server tests. See [AGENTS.md](AGENTS.md) for development checks.
- `dist/webos/` holds local IPK builds. On Windows, run `.\update-webos.ps1 -BuildOnly` to build without a TV.

Feedback and contributions are welcome through issues and pull requests.
