---
name: project-dashboard
description: Build lightweight, self-hosted live operational dashboards for running projects, background jobs, distributed workers, training runs, builds, pipelines, or local services. Pairs a zero-dependency Python stdlib server (hybrid pull/push telemetry, command queue, rolling throughput, automatic Tailscale Serve HTTPS and tailnet HTTP serving) with a single-file frontend-craft Operate Mode UI (solid matte surfaces, bundled fonts, custom SVG tab icon via draw-icons, dual spatial + quantitative progress visuals, smooth 1s client extrapolation, and mobile-first ergonomics). Use whenever the user asks to build a project dashboard, job monitor, worker status page, live progress tracker, or local control panel for a running task.
---

# Project Dashboard

Build calm, zero-dependency, self-hosted operational dashboards for long-running projects, background jobs, multi-machine workers, builds, and pipelines. Pair a single-file Python `ThreadingHTTPServer` backend with a single-file `index.html` frontend styled in `frontend-craft` Operate Mode so the dashboard runs anywhere with zero build step and stays fast and reachable on desktop and mobile over Tailscale.

## Companion Skills

- **`frontend-craft`**: Follow its Operate Mode aesthetic rules (100% solid opaque matte surfaces, tonal hierarchy over border clutter, corner-anchored Bayer blob, bottom-edge halftone primary CTA, clean solid `6px` progress bars, bundled SIL OFL typography, and zero layout shift).
- **`draw-icons`**: Design a custom, domain-specific SVG icon for the browser tab favicon (and any bespoke status or worker marks) so the dashboard tab is immediately recognizable alongside other open tabs.

## When to Use

- Monitoring a long-running local or distributed job (batch processing, world generation, ML training, video encoding, scraping, indexing, or sync pipelines)
- Controlling workers across multiple machines (including firewalled or Windows/macOS/Linux peers) from a phone or browser over Tailscale or LAN
- Adding a live status, progress, throughput, ETA, and control panel to an active coding or infrastructure project without introducing a Node build chain or database

## Architecture Default

Keep the entire dashboard self-contained in one folder with zero third-party packages:

```text
dashboard/
├── server.py          # Stdlib ThreadingHTTPServer + telemetry aggregation + Tailscale exposure
├── index.html         # Single-file UI (inline CSS + vanilla JS, no build step)
└── fonts/             # Bundled SIL OFL fonts served from /fonts/
    ├── FunnelDisplay.ttf
    ├── DepartureMono-Regular.woff2
    ├── GeistMono.ttf
    └── Inter.ttf
```

Copy the four font files from the global skills hub `fonts/` directory (or user font directory) so the dashboard renders identically offline on phones and other machines.

## Step 1: Design the Telemetry, Controls, and Tailscale Access

Define the data model before writing code so the server stays stateless or backed by lightweight JSON/filesystem reads. Read `references/server-and-telemetry.md` for full patterns.

1. **Choose the telemetry topology:**
   - **Local process / filesystem inspection:** Read status JSON files, output directories, or check active processes (for example `pgrep` or PID files) directly in `server.py`.
   - **Pull from HTTP peers:** Poll peer worker endpoints with short timeouts (`2-4s`) and an in-memory cache TTL (`4s`) so multiple open browser tabs never hammer workers.
   - **Push heartbeats for firewalled or cross-OS workers:** Expose `POST /api/worker/<id>` so remote workers push state on a cadence (`5-15s`) and receive queued control commands (`command`, `cmd_ts`) in the heartbeat response. Mark a push worker offline once heartbeat age exceeds `60s`.
2. **Compute honest throughput and ETA:**
   - Expose a primary `GET /api/status` endpoint for live state and a secondary `GET /api/rate` endpoint (or cached window) for active-only rolling throughput (for example a 5-minute window that ignores paused or idle gaps).
   - For parallel workers, calculate combined ETA as `max(worker_etas)` rather than summing or averaging them, because total wall-clock completion is gated by the slowest active branch.
3. **Add safe, idempotent controls:**
   - Provide clear `POST /api/control` actions (`start`, `stop`, `pause`, `resume`, or one-shot overrides like `skip_idle` with a short grace window so a stale signal does not immediately re-trigger).
   - Keep write endpoints limited to explicit allowlisted actions.
4. **Ensure automatic Tailscale access:**
   - Never leave a dashboard localhost-only by accident. Always make it reachable across the user's tailnet out of the box.
   - Detect the Tailscale CLI (on `PATH` or inside the macOS Tailscale app bundle), inspect its JSON status to confirm the tailnet is running, and read the node MagicDNS hostname and Tailscale IP.
   - **Primary path (Private Tailscale Serve HTTPS):** Support a `--tailscale auto|on|off` flag (default `auto`). When active, publish a private tailnet HTTPS proxy to the local dashboard port via Tailscale Serve and register `atexit`/`SIGTERM` cleanup to turn that Serve rule off cleanly on shutdown.
   - **Fallback and push-worker path (Direct Tailnet HTTP):** Bind `ThreadingHTTPServer` to `0.0.0.0:PORT` so direct `http://<magicdns-or-tailscale-ip>:<port>` works immediately if Tailscale HTTPS Certificates are not enabled or when remote workers post heartbeats to `/api/worker/<id>`.
   - Print both the local URL and the exact Tailscale URL at startup, include `tailscale_url` in `GET /api/status`, and display a quiet clickable Tailscale link in the dashboard header when active.

## Step 2: Build the Frontend in `frontend-craft` Operate Mode

Read `references/ui-and-visuals.md` for exact color tokens, layout patterns, and mobile rules.

1. **Apply the solid matte palette and typography:**
   - Default to Ash dark matte (`#101214` ground, `#171A1E` surface, `#20242A` inset, `#ECE7DC` ink, `#939AA4` muted, `rgba(236,231,220,0.08)` seams) or pair it with Paper light matte via `prefers-color-scheme` when the user wants OS theme sync.
   - Assign distinct semantic accents per worker or state (`#E86A2C` amber for primary active work, `#56C2FF` sky for a secondary worker, `#6FA686` sage for completed/synced, `#4B525E` muted slate gray for inactive bars). Never use translucent glassmorphism or dithered progress bars.
   - Serve bundled fonts locally from `/fonts/`: `Funnel Display` (`-0.07em`) for headings, `Departure Mono` (`11px` uppercase) for labels and status pills, `Geist Mono` (`tabular-nums`) for live numbers and timers, and `Inter` for controls and verbose status copy.
2. **Pair two complementary progress visuals:**
   - **Spatial or structural live visual:** Render a domain-specific view that shows *where* work is happening (for example a pixelated 2D canvas grid, pipeline stage DAG, shard/partition map, or active queue timeline) with worker-colored states and pulsing active indicators.
   - **Quantitative summary + KPI strip:** Pair the visual with an oversized `tabular-nums` completion percentage, a solid `6px` rounded progress bar that turns muted gray (`#4B525E`) whenever the job is not actively running, and a compact 3-cell KPI strip (remaining items, active throughput, combined ETA).
   - **Per-worker detail cards:** Place worker cards below with human-readable status strings (never raw enum codes alone), per-worker progress bars, heartbeat/freshness indicators, and Start/Stop controls with dynamic disabled states. Add an optional compact log or activity tab only when debugging or operator notes are genuinely needed.
3. **Extrapolate smoothly between relaxed polls:**
   - Poll `/api/status` every `10s` and `/api/rate` every `30s` to keep network and battery usage minimal.
   - Run a `1s` client-side `renderEstimatedTick` loop that advances elapsed/idle timers (`+1s`), decrements active ETAs (`-1s`), and smoothly interpolates progress (`done + avg_rate * dt`), snapping cleanly to server ground truth on each sync.
4. **Add a custom SVG browser tab icon (`draw-icons`):**
   - Use the `draw-icons` skill to design a clean, high-contrast custom SVG icon tailored to the project (legible at `16x16` tab size, using the dashboard's matte palette and primary accent).
   - Wire it as `<link rel="icon" type="image/svg+xml" href="...">` (inlined as a data URI or served from `/favicon.svg`) so the browser tab never falls back to a generic globe or triggers `/favicon.ico` 404s.
5. **Make mobile a first-class surface (`<= 540px`):**
   - Set `viewport-fit=cover`, dark `theme-color`, and `apple-mobile-web-app-capable` so the dashboard feels native when pinned to a phone home screen.
   - Enforce `44px` minimum touch targets, single-column collapse, stacked key/value rows with `overflow-wrap: anywhere`, and a scaled-down ambient corner Bayer blob so nothing clips or overflows horizontally.

## Step 3: Verify Before Handing Off

Run concrete checks before finishing:

1. **Syntax check the backend:** Run `python3 -m py_compile server.py`.
2. **Smoke-test the HTTP server and Tailscale access:** Start `server.py` on an ephemeral or target port, verify `GET /`, `GET /api/status`, `GET /api/rate`, and `GET /fonts/FunnelDisplay.ttf` return HTTP `200`, verify a mock `POST /api/worker/<id>` or `POST /api/control` updates state cleanly, and confirm the printed Tailscale URL is actually reachable over the tailnet.
3. **Check desktop and mobile viewports:** Verify zero console errors (including a crisp SVG tab icon with no `/favicon.ico` 404s), zero horizontal overflow at `390px` width, crisp `tabular-nums` alignment during `1s` ticks, inactive bars turning muted gray, and zero layout shift on poll refresh.

## Gotchas

- **Localhost-only trap:** Binding only to `127.0.0.1` without an active Tailscale Serve proxy makes the dashboard unreachable from your phone or other tailnet machines. Always bind `0.0.0.0:PORT` and wire up automatic Tailscale Serve HTTPS with a clear direct tailnet HTTP fallback URL.
- **Polling too fast:** Polling heavy endpoints every `1s` drains battery and stalls single-threaded workers. Always separate `10s` server sync from `1s` client-side visual ticking.
- **Misleading average ETAs:** Averaging or adding worker ETAs hides bottlenecks when one worker is slower or paused. Always report the bottleneck (`max` of active worker ETAs) and clarify when a worker is paused or offline.
- **Colored bars on paused jobs:** Leaving an amber or blue fill on a stopped/paused progress bar tricks the eye into thinking work is still running. Turn the bar fill to `#4B525E` whenever a worker or job is idle, paused, or offline.
- **Noisy chrome:** Keep the ambient 4x4 Bayer blob anchored directly on the literal bottom-right corner vertex (`15fps`, `prefers-reduced-motion` aware) and keep every card 100% solid opaque so telemetry stays effortlessly readable.
