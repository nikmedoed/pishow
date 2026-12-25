# Pishow – A Minimal Slideshow for Legacy Devices

Pishow is a lightweight slideshow solution designed specifically for older devices—including outdated smart TVs and
tablets. It delivers a simple HTML page that continuously cycles through images and videos stored on your network. With
no reliance on JavaScript (using meta refresh instead), Pishow is ideal for browsers with limited or no scripting
support.

---

## Features

- **Multi-Device Operation:**  
  Each device maintains its own media queue and state, ensuring personalized playback and seamless resumption across
  sessions.

- **Persistent State & Queue Management:**  
  Device-specific settings and media queues are saved to disk using lightweight binary files. The media list updates
  automatically as files are added, removed, or modified.

- **Device Identification:**  
  Unique identifiers are generated based on the device’s user-agent and IP address, allowing each device to have its own
  configuration.

- **Flexible Media Support:**  
  Supports images and videos in various formats, depending on your device's capabilities.

- **Customizable Settings Panel:**  
  Each device can be individually configured via a settings page (`/go`):
    - **Photo Display Time:** Set the duration (minimum 5 seconds) for which photos are shown.
    - **Only Photo Mode:** Display only images and skip videos.
    - **Sequential Mode:** Play media in sequential order (new media are appended without random shuffling).
    - **Counters & File Names:** Optionally display playback counters and file names.
    - **Video Background Mode:** Choose between continuous video playback or a static background. In static mode, a
      frame is extracted from the video; if that fails, an image from the library is used, or a gradient is generated as
      a fallback.

- **Admin Panel:**  
  Accessible at `/admin`, the admin panel provides:
    - An overview of all connected devices along with their settings and current media queue status.
    - Controls to update the media list, clear individual device queues, delete devices, and remotely edit device
      settings.

- **Automatic Media Conversion:**  
  New media files can be uploaded (via the admin panel or directly to the designated folder) and are automatically
  converted—images are compressed and resized (up to 3840×2160 at ~60% quality) and videos re-encoded to MP4—using
  FFmpeg and supporting libraries.  
  *Install FFmpeg separately. The Python dependencies include pillow-heif.*

---

## Why Pishow?

Many modern slideshow solutions rely on JavaScript and heavy frameworks that can cause compatibility issues on older
devices. Pishow offers a minimalist, resource-efficient alternative by using:

- **No Scripts:** Pure HTML with meta refresh.
- **Customizable, Device-Specific Settings:** Each device can be tailored to its own capabilities.
- **Low Resource Consumption:** Designed to run smoothly on legacy hardware.

---

## Supported Formats & Media Recommendations

*Compatibility depends on your device’s codecs and supported formats.*

**Recommended:**

- **Images:** `.jpg`, `.jpeg`, `.png`
- **Videos:** `.mp4`, `.mov`

> **Note:** Video duration detection may not work perfectly for all formats. Converting media with tools like `ffmpeg`
> is recommended for non-standard formats.

---

## Tested Devices

| Device                      | OS/Browser                                                  | Notes                                                                                                                  |
|-----------------------------|-------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| **LG Smart TV (webOS 3.0)** | Mozilla/5.0 (Linux; NetCast) AppleWebKit/537.31 Chrome/38.0 | Runs continuously for over 2 hours. Some devices may not support video looping—static background mode is used instead. |
| **iPad 2 (16GB)**           | Safari (iOS 9.3.5)                                          | Stable playback with full support for customizable settings.                                                           |

*Note:* On devices with limited RAM or when playing very large files, playback may be interrupted. For example, one
tested TV restarted when attempting to display a panorama image with a resolution of 12,000+ pixels and a size over
24MB.

---

## Preparing Your Media

For optimal performance, consider the following tips:

- **Compress Videos:**  
  Use my [easy-video-compress](https://github.com/nikmedoed/easy-video-compress) tool first. It’s a small FFmpeg-based
  compressor with a drag-and-drop GUI: drop a batch of videos, get compressed outputs in parallel, with a simple mode
  toggle for size targeting or CRF quality.

  If you prefer a browser tool, [Rotato Video Compressor](https://tools.rotato.app/compress) is a good backup.

  A recommended ffmpeg command (often better than Rotato) is:
    ```bash
    ffmpeg -i input.mp4 -c:v libx264 -preset slow -crf 30 -pix_fmt yuv420p -movflags faststart -c:a aac -b:a 128k output.mp4
    ```

- **Resize Images:**  
  Resize images to match your display resolution, set JPEG quality to 60–70%, and remove unnecessary metadata.

> **Tip:** If your device struggles with rotated videos (a common issue with mobile recordings), re-encoding will ensure
> correct rotation and aspect ratio since many decoders do not honor the rotate attribute.

---

## Installation & Deployment

### 1. Clone the Repository

```sh
git clone https://github.com/nikmedoed/pishow.git
cd pishow
```

### 2. Set up dependencies

Use Python 3.10+ (tested on 3.13 Linux ARM64 and 3.14 Windows), uv, FFmpeg,
ffprobe and libmediainfo. Run from the checkout root.

```sh
uv sync --locked
cp example.env .env
chmod 600 .env
```

Set MEDIA_DIR in .env to the existing library on the mounted disk. Keep storage/
on a local writable filesystem outside the synced gallery. The server retries
when the configured directory is missing. Use a subdirectory of the mount so
an empty mount point cannot be mistaken for the real gallery. Keep the app on
a trusted LAN. The admin interface has no authentication.

```sh
.venv/bin/python run.py
```

Open port 8000 for development. The Starlette slideshow lives at /, settings at /go
and administration at /admin. GET /health checks HTTP readiness without
registering a device or advancing playback. It stays healthy without a disk.

### Syncthing and conversion

When the library is inside a Syncthing folder, configure SYNCTHING_AUTO_PAUSE=true,
SYNCTHING_API_URL, SYNCTHING_FOLDER_ID and SYNCTHING_API_KEY in the private .env.
Pishow uses HTTPX to talk to Syncthing during conversion. It resumes the folder
only if it successfully requested a change from running to paused. Keep the
service running until conversion finishes when possible. A hard shutdown can
interrupt the resume request.

The converter publishes completed files via a temporary file in the destination
directory. Name collisions get a numeric suffix. Failed originals remain in
`uploaded_raw` with a `.pishow-error.txt` report appended to the full filename.
A failed path is skipped for the rest of the current run and retried on a later run.

### Device queue storage

Keep one server worker. Each queue file starts with the original pickle list.
For snapshots of at least 256 items, each advance appends an 8-byte record
containing the remaining length and its bitwise complement. Reordering or
finishing the queue replaces the snapshot. Recovery ignores an incomplete
tail and rewrites the snapshot on the next save. Older releases can read the
list but ignore the records, so a downgrade may repeat slides from that cycle.

### 3. Linux systemd service

For a new production checkout use a dedicated service account and a separate
venv. Replace the example paths and user below. Keep one worker to avoid
multiple observers and competing queues.

```sh
uv venv venv --python 3.13
uv pip install --python venv/bin/python -r requirements.txt
```

Example /etc/systemd/system/pishow.service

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

Run `sudo systemctl daemon-reload` and `sudo systemctl enable --now pishow.service`.
The app reads .env itself. Keep SSH private keys in the workstation SSH agent
or ~/.ssh and the Syncthing API key only in the server .env (mode 600).

### Updating the board

Use Git Bash on Windows or Bash on Linux. Configure the local Git remote
`srv` as `ssh://user@host/absolute/path/to/pishow` using the service account.
Verify the host key before first use. The board needs uv, tar, flock, curl,
Git, a clean main checkout and passwordless permission for only
`systemctl restart pishow.service`. The default health port is 7777.
Set PISHOW_PORT in the remote shell for another port.

```sh
bash deploy.sh --check
# After committing the tested changes on main
bash deploy.sh --apply
```

Check mode copies application sources, tests and dependency files to a
temporary directory on the board, installs locked wheels and runs pytest.
It leaves the running app and its environment alone. Apply pushes the commit
to a candidate ref on srv, repeats checks from that commit, requires a fast-forward
and checks the converter lock before updating the checkout and venv in place.
It restarts systemd and probes /health. No push to origin is required.
Avoid concurrent uploads or conversions during deployment.

There is no automatic rollback. If an update fails after merge, inspect
`journalctl -u pishow.service -n 80` locally on the board. Revert the affected
commit(s) on local main and deploy the resulting forward commit. Keep a backup
of .env and storage/ before migrations. Never remove the gallery to repair code.

---

## Feedback & Contributions

If you find Pishow useful or have suggestions for improvement, please open an issue or submit a pull request.

---

## Development Ideas

The first version was based on JavaScript with modern styles and transition effects. This version is minimalistic. If
you’d like to implement a modern mode with advanced features, feel free to fork the project and contribute.

---

## Acknowledgements

Pishow leverages [iphone-inline-video](https://github.com/fregante/iphone-inline-video) for improved video support on
iPads and iPhones running iOS below 10. The server selects this script by user agent.
It supports inline playback and autoplay where native video is limited. Ordinary links
and timed HTML refresh work even when scripts are disabled. Many thanks to fregante and all contributors!

---

*This README is current as of the latest update. Contributions and feedback are welcome.*

### Плавный показ и музыка MPD

В `/go` или в настройках устройства через `/admin` включите **JavaScript (seamless slideshow)**
и при необходимости **Music (MPD stream)**, затем нажмите **Save Settings**.
Если браузер блокирует автозапуск, коснитесь экрана для звука.
Pause останавливает смену кадров. Музыка и звук видео независимы.
Для фото и роликов с одной фоновой музыкой оставьте Video sound выключенным.
Для классического показа выключите **JavaScript (seamless slideshow)**. В режиме JavaScript на iOS до 10 и при отключённых скриптах используется классический показ.

Pishow подключается к MPD по TCP (`MPD_HOST=127.0.0.1`, `MPD_PORT=6600`,
без пароля). Браузер слушает поток с того же хоста на порту 8000 по пути
`/stream.mp3`. Для другого адреса задайте `MPD_STREAM_URL` в `.env`.
Для HTTPS нужен доступный браузеру HTTPS-поток, например через обратный прокси.
Используйте управление MPD только в доверенной сети.

При открытии показа с музыкой используется общая очередь MPD. Пустая очередь
заполняется из for_all или for_all.m3u, затем ищет папку main. Если её нет,
используется вся библиотека MPD. Алиса и автоматизации Home Assistant не нужны. Очередь
перемешивается. Включается repeat, отключаются single, random и consume,
crossfade выставляется на 3 секунды. Переключайте треки с телефона в клиенте MPD.
При отсутствии подключений к порту потока в течение минуты Pishow ставит
локальный MPD на паузу, если его единственный аудиовыход — httpd.
Проверка использует Linux-команду ss. При заданном MPD_STREAM_URL укажите
локальный порт MPD HTTP через MPD_STREAM_PORT, чтобы включить автопаузу.
Pishow не требует Home Assistant и не запускает второй таймер пополнения очереди.
