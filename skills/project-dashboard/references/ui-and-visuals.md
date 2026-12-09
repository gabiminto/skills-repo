# UI and Visual System (Operate Mode)

Follow `frontend-craft` Operate Mode so the dashboard stays calm, scannable, and high-craft on both `1440px` desktop monitors and `390px` phones.

## Solid Matte Color Tokens

Default to **Ash dark matte** (100% solid opaque surfaces, zero glassmorphism or `backdrop-filter`). If the user requests OS theme sync, add a `@media (prefers-color-scheme: light)` block with the **Paper light matte** tokens below.

```css
:root {
  /* Ash dark matte (default) */
  --bg: #101214;
  --surface: #171A1E;
  --surface-sub: #20242A;
  --ink: #ECE7DC;
  --muted: #939AA4;
  --seam: rgba(236, 231, 220, 0.08);

  /* Semantic accents */
  --accent-primary: #E86A2C;   /* Active primary worker / CTA */
  --accent-secondary: #56C2FF; /* Secondary parallel worker */
  --accent-done: #6FA686;      /* Synced / completed */
  --accent-inactive: #4B525E;  /* Paused / idle / offline bars */
  --accent-danger: #D9534F;    /* Error / failed state */

  /* Dither bindings */
  --dither-ink: #ECE7DC;
  --dither-paper: #101214;
}

/* Optional OS Light/Dark sync */
@media (prefers-color-scheme: light) {
  :root[data-theme="auto"] {
    --bg: #F2EDE4;
    --surface: #FAF7F0;
    --surface-sub: #EBE5D9;
    --ink: #16181A;
    --muted: #5C636E;
    --seam: rgba(22, 24, 26, 0.08);
    --accent-primary: #C93B1D;
    --accent-secondary: #1E7FB8;
    --accent-done: #3E7B59;
    --accent-inactive: #A9A59B;
    --dither-ink: #16181A;
    --dither-paper: #F2EDE4;
  }
}
```

## Bundled Typography Roles

Load all four SIL OFL fonts from `/fonts/` with `font-display: swap`:

- **`Funnel Display`** (`letter-spacing: -0.07em`): Page title and major section titles.
- **`Departure Mono`** (`11px`, uppercase, `letter-spacing: 0.06em`): Eyebrow labels, status pills, badge tags, and KPI captions.
- **`Geist Mono`** (`font-variant-numeric: tabular-nums`): Oversized completion percentage, rates, counts, ETAs, and timestamps so `1s` ticks never jitter horizontally.
- **`Inter`**: Buttons, human-readable status explanations, and secondary descriptions.

## Corner-Anchored Bayer Blob and Button Halftone

- **Ambient corner blob:** Place a single compact canvas anchored directly on the literal bottom-right corner vertex `(w, h)` using a 4x4 Bayer matrix, `2px` cells, soft low-contrast ink blend (`~0.14-0.15`), `+ 0.03125` threshold offset, and a field cutoff floor (`Math.max(0, field - 0.18)`) so it fades to literal `0` with zero box or circular clipping. Throttle animation to `~15fps` and freeze on `prefers-reduced-motion: reduce`. Scale it down on screens `<= 540px`.
- **Primary action button:** Keep the button face solid and label crisp. Apply a fine halftone dot fade strictly along the bottom edge using CSS `mask-composite` (`source-in` / `intersect`), subtly brightening on hover while keeping button opacity at `1`.

## Dual Progress Visual Layout

Structure the page in three calm bands separated by whitespace (`8px` grid) and tonal shifts (`--bg` -> `--surface` -> `--surface-sub`):

1. **Top Hero Split (2 columns on desktop, stacked on mobile):**
   - **Left: Domain-specific spatial or structural live visual.** Choose the visual that best reveals *where* progress is happening:
     - 2D grid / canvas map (for spatial chunks, tiles, or image/video frames) with `image-rendering: pixelated`, per-worker fill colors, and pulsing cursors on active cells.
     - Stage pipeline / shard strip (for ETL, builds, or multi-step jobs) showing queued, active, done, and failed units.
     - Compact live throughput sparkline when work is purely streaming with no spatial geometry.
   - **Right: Quantitative Summary Panel.** Oversized `tabular-nums` overall percentage, a clean solid `6px` rounded progress bar (never dithered, switching to `--accent-inactive` whenever no worker is actively running), a 3-cell KPI strip (Remaining, Rolling Rate, Combined ETA), and a concise human-readable overall status line.
2. **Per-Worker / Per-Node Detail Grid:**
   - One solid `--surface` card per worker with: worker name + semantic color dot, human-readable status string (for example `"Generating region 14,-8 - 42 chunks/s"` or `"Idle - waiting for schedule"`), solid `6px` bar (colored when active, `--accent-inactive` when idle/paused/offline), key-value telemetry rows, and explicit `Start` / `Stop` controls with clear `disabled` states.
3. **Optional Secondary Drawer or Tab (only when needed):**
   - Add a quiet Logs, Transfers, or Operator Notes tab only if the project produces actionable messages or needs operator handoffs. Skip it for simple single-purpose monitors.

## Browser Tab Icon (SVG Favicon via `draw-icons`)

- Use the `draw-icons` skill to craft a bespoke, simple SVG metaphor for the project (bold shapes on a clean `24x24` or `32x32` viewBox so it stays unmistakable at `16x16` browser tab size).
- Pair the dashboard's solid ground (`#101214`) or rounded tile with crisp `#ECE7DC` / `#E86A2C` geometry (or include an internal `<style>` with `@media (prefers-color-scheme: light)` when OS theme sync is enabled).
- Embed directly in `<head>` via `<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,...">` (or serve `/favicon.svg` from `server.py` with `image/svg+xml` MIME type) so there are zero external dependencies and zero `/favicon.ico` 404s.

## Mobile-First Rules (`<= 540px`)

- Include `<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">`, `<meta name="theme-color" content="#101214">`, and `<meta name="apple-mobile-web-app-capable" content="yes">`.
- Respect safe-area insets (`env(safe-area-inset-top)`, `env(safe-area-inset-bottom)`).
- Collapse multi-column grids to `1fr`, stack key/value rows vertically when needed, apply `overflow-wrap: anywhere` to hostnames/paths/status strings, and enforce `min-height: 44px` on every interactive button or toggle.
