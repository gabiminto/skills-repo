# Server and Telemetry Patterns

Use zero-dependency Python 3 standard library modules (`http.server`, `socketserver`, `threading`, `urllib.request`, `json`, `time`, `pathlib`, `subprocess`) so the dashboard runs on macOS, Linux, or Windows with no virtualenv or package installation.

## Core Server Skeleton

- Subclass `ThreadingHTTPServer` with `allow_reuse_address = True` and `daemon_threads = True` so restarts are instant and concurrent browser/worker requests never block each other.
- Serve static files (`index.html` and `/fonts/*`) with explicit MIME types (`text/html; charset=utf-8`, `font/woff2`, `font/ttf`) and `Cache-Control: public, max-age=604800` on `/fonts/*` so mobile browsers do not re-download fonts on refresh.
- Return `Cache-Control: no-store` on all `/api/*` JSON responses.

## Hybrid Pull + Push Telemetry

Combine three lightweight collection mechanisms depending on where workers live:

1. **Pull HTTP peers (with cache TTL):**
   - Query local or Tailscale HTTP worker endpoints with a `2-4s` timeout.
   - Cache the aggregated status dict in memory for `4s` behind a `threading.Lock` so multiple open tabs share one upstream poll.
2. **Push heartbeats (`POST /api/worker/<id>`):**
   - Use push heartbeats for workers behind firewalls, NAT, or running on Windows/remote hosts where opening an inbound port is inconvenient.
   - Store the latest payload plus `last_seen = time.monotonic()` in an in-memory dict (and optionally persist a lightweight JSON snapshot to disk if crash recovery matters).
   - Mark a worker `offline` when `time.monotonic() - last_seen >= 60`.
   - **Piggyback control commands in the heartbeat reply:** When an operator clicks Start/Stop in the UI, queue `{ "command": "stop", "cmd_ts": time.time() }` for that worker and return it in the JSON body of the worker's next `POST /api/worker/<id>` response. Clear or acknowledge the command once the worker reports the new state or echoes `cmd_ts`.
3. **Local OS and filesystem probes:**
   - Scan staging/output directories with `os.scandir()` for item counts and byte totals.
   - Detect active background transfers or helper processes (for example `rsync --server`, `ffmpeg`, or compiler workers) via `pgrep -f` with a short timeout and graceful fallback when `pgrep` is unavailable.

## Active-Only Rolling Throughput and Parallel ETA

Raw instantaneous rates jitter wildly, while all-time averages drag down after a long pause.

- Maintain a rolling deque of `(timestamp, completed_count, is_active)` samples over the last `5` minutes (`300s`).
- Compute throughput strictly across intervals where `is_active` is true so paused or idle gaps do not artificially depress the rate.
- Expose this via `GET /api/rate` (polled every `30s`) or include `rate_5m` in `/api/status`.
- For `N` parallel workers with remaining items `rem_i` and active rates `rate_i`:
  - Per-worker ETA: `rem_i / rate_i` when active and `rate_i > 0`, else `null`.
  - Combined parallel ETA: `max(eta_i for active workers)` when workers own disjoint partitions, or `sum(rem_i) / sum(rate_i)` when all workers pull from one shared queue. State which model applies in the UI tooltip or subtitle.

## Client-Side 1s Extrapolation Contract

Keep polling relaxed (`10s` for `/api/status`, `30s` for `/api/rate`) and let the browser tick smoothly every `1s`:

- Record `lastSyncMs = Date.now()` on every successful `/api/status` response.
- Each second, compute `dt = (Date.now() - lastSyncMs) / 1000` (clamped to `<= 15s` so a sleeping laptop tab never extrapolates into nonsense).
- Advance elapsed/idle timers by `+dt`.
- For actively running workers only, decrement ETA by `-dt` (clamped at `0`) and estimate completed units as `min(total, done + rate_per_sec * dt)`.
- Snap cleanly back to authoritative server values on the next `/api/status` sync.

## Grace Windows for One-Shot Controls

When a control overrides an automatic condition (such as "Skip idle" or "Force start" on a worker that polls every `10-15s`), hold the optimistic UI state for a `15-20s` grace window (`overrideUntilMs`) so an in-flight status response does not flip the button back before the worker processes the command.

## Tailscale Access and Deployment

Always make the dashboard reachable across the user's tailnet with zero manual port-forwarding:

1. **Locate the Tailscale CLI:** Check `shutil.which("tailscale")`, falling back to the macOS Tailscale app bundle CLI if it is not on `PATH`.
2. **Inspect live tailnet status:** Query Tailscale JSON status (5s timeout). Confirm `BackendState == "Running"`, extract `Self.DNSName` (strip trailing `.`), and read `Self.TailscaleIPs[0]` (IPv4 `100.x.y.z`).
3. **Primary path - Private Tailscale Serve HTTPS (`--tailscale auto|on|off`, default `auto`):**
   - Start a background private Tailscale Serve HTTPS proxy on `<port>` forwarding to the local server.
   - Expose `https://<dns_name>:<port>` as `tailscale_url` in startup logs and `GET /api/status`, and render a subtle clickable Tailscale link in the dashboard header.
   - Register `atexit` and `SIGTERM`/`SIGINT` cleanup to turn off that Tailscale Serve HTTPS rule when the server exits so stale rules do not linger.
4. **Fallback and push-worker path - Direct Tailnet HTTP:**
   - Bind `ThreadingHTTPServer` to `0.0.0.0:<port>` (configurable via `PORT` env var or `--port`) so `http://<dns_name>:<port>` and `http://<tailscale_ip>:<port>` work immediately even if Tailscale HTTPS Certificates are not enabled, and so remote workers can POST heartbeats to `/api/worker/<id>` without TLS trust friction.
   - If Tailscale Serve is unavailable, log the exact reason clearly (for example reminding the user to enable HTTPS Certificates in Tailscale DNS settings) and print the direct `http://<dns_name>:<port>` fallback URL.
   - If a Linux host runs `ufw` or `firewalld` and direct port access is blocked, either rely on Tailscale Serve (which proxies locally without opening a firewall port) or allow the port on the `tailscale0` interface only.
5. **Process supervision:** Run under `systemd --user` on Linux, `launchd` on macOS, or inside a dedicated `rex` pane so stdout/stderr logs and startup Tailscale URLs stay inspectable.
