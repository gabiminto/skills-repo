# Frontend Craft Stack & Component Recipes

Concrete component patterns synthesized from the curated UI stack (`shadcn/ui`, `Radix UI`, `Tailwind CSS`, `Tabler Icons`, `Sonner`, `Vaul`, `cmdk`, `Recharts`, `Tremor`, `Magic UI`, `Mantine`, `daisyUI`, `Storybook`, `Impeccable`, `Anthropic frontend-design`) and companion skills (`shadcn`, `ui-design-brain`, `web-design-guidelines`).

## 1. Companion Skill Division of Labor

| Skill | Responsibility | Guardrail |
| :--- | :--- | :--- |
| **`frontend-craft`** | Aesthetic direction (minimal two-tone palette, ordered Bayer dithering, bundled SIL OFL typography, tonal surface restraint) | Owns look, palette, dithering, and font rules |
| **`dithercn`** | Dither engine & restrained placement (organic corner Bayer blobs, CSS mask-composited edge fades) | Bind to `--dither-ink` / `--dither-paper`; keep main content clear, surfaces 100% opaque, and avoid dithered progress bars |
| **`draw-icons`** | Custom SVG icon set design, `icons.yaml` DNA, lint/render/sheet verification, and inline `currentColor` wiring | Match the product's surface aesthetic and corner/stroke rhythm; never render inline icons with `<img src>` |
| **`shadcn`** | Real `shadcn/ui` CLI workflow (`info --json`, `docs`, `add --dry-run`), CVA variants, Radix/Base UI composition | Keep `frontend-craft` semantic tokens and tonal surfaces (no harsh borders) |
| **`ui-design-brain`** | 60+ component ergonomics (8px grid, single primary CTA per section, sticky right-aligned tables, skeleton states, no rainbow badges) | Apply `frontend-craft` fonts & two-tone tokens rather than generic SaaS blue |
| **`web-design-guidelines`** | Final `file:line` accessibility, contrast, spacing, and interaction audit | Run once after build, fix in one batch |
| **`fix-layout-shift`** | Cold-cache throttled CLS audit across desktop/mobile loads & interactive flows | Fix root causes (reserved space, `aspect-ratio`, `size-adjust` font fallbacks, `tabular-nums`, content-sized skeletons) |

## 2. Modern Surface & Dither Placement Rules

- **100% solid opaque tonal separation (no transparency, no boxed rectangles):** Use 3 solid matte tonal levels (`--bg` canvas, `--surface` elevated region, `--surface-sub` inset control) with `10px–16px` radii and zero `backdrop-filter`/transparency. Reserve subtle seams (`opacity 0.08`) for repeated list/table rows.
- **One primary CTA per section:** Use verb-first labels (`Queue request`, `Set end time`, `Save changes`), never vague `Submit`.
- **Restrained badges & meters:** Max 1–2 word muted tonal pills (no rainbow borders). Use clean `6px` rounded solid semantic bars (no dithered bar fills), monochrome `currentColor` brand/agent icons, and dimmed gray styling on dependent short-window bars when a parent ceiling is exhausted.
- **Element-matched dithering (`dithercn`):**
  - *Backgrounds:* Compact, gently drifting 3-lobe Gaussian metaball blobs in `2px` ordered Bayer cells tucked strictly into the bottom corners (`~0.15` ink blend, `+0.03125` Bayer offset, and a `0.18` field cutoff floor inside a generous bounding box so zero square or circular clipping ever appears). Throttle to ~15fps and respect `prefers-reduced-motion`.
  - *Primary buttons:* CSS `mask-composite` (`source-in` / `intersect`) bottom-edge halftone fade in `var(--bg)` that brightens subtly on hover while keeping the button surface solid (`opacity: 1`) and label untouched.

## 3. Concrete Component Recipes

- **Styling & layout (`tailwindcss` + `shadcn`):**
  - Use `flex flex-col gap-4` (not `space-y-4`), `size-10` (not `w-10 h-10`), `truncate`, and `cn()` for conditional classes.
  - Never hardcode raw color utilities (`bg-blue-500`, `text-emerald-600`) inside components; always bind to semantic CSS variables (`bg-surface`, `text-muted-foreground`, `bg-primary`).
- **Forms (`shadcn` + `radix-ui/primitives`):**
  - Wrap controls in `FieldGroup` → `Field` → `FieldLabel` + control + `FieldDescription` with `data-invalid` / `aria-invalid` on error.
  - Use `ToggleGroup` + `ToggleGroupItem` for 2–5 mutually exclusive options (e.g., theme mode or response mode) instead of manually styled button loops.
- **Overlays & mobile ergonomics (`vaul` + `radix-ui/primitives`):**
  - Use `Dialog` for centered confirmations (always include `DialogTitle`), `Sheet` (`320–480px`) for desktop side panels, and `Vaul` bottom-sheet `Drawer` on mobile (`390px`) with `env(safe-area-inset-bottom)`.
- **Feedback & command (`sonner` + `cmdk`):**
  - Use `toast()` / `toast.promise()` from **Sonner** for transient confirmations (auto-dismiss 4–6s, undo on destructive actions, max 3 visible).
  - Use **cmdk** inside a `Dialog` for `Cmd+K` quick actions on `Operate` surfaces.
- **Data visualization & icons (`recharts`, `tremor`, `tabler-icons`):**
  - Wrap **Recharts** in responsive containers (or `shadcn` `Chart`) with `font-variant-numeric: tabular-nums` and accessible tooltips; use **Tremor** for fast KPI sparklines and bar lists.
  - Use **Tabler Icons** (`@tabler/icons-react`) at `stroke={1.5}` or `1.75`; inside buttons pass `data-icon="inline-start"` without manual `w-4 h-4` overrides.
- **Escape hatches (`mantine`, `daisyui`, `magicui`, `storybook`):**
  - Pick **one** primary component system per app — never mix Mantine, daisyUI, and shadcn/ui together.
  - Use **Magic UI** at most 1–2 focal accents on `Persuade`/`Experience` pages (respect `prefers-reduced-motion`).
  - Use **Storybook** to verify `default`, `loading`, `empty`, `error`, `disabled`, dark/light, and `390px` mobile states in isolation.

## 4. Curated Open-Source Typography Roles

| Role | Fonts | Source | Styling & Guardrails |
| :--- | :--- | :--- | :--- |
| General Headers & Heroes | **Funnel Display** | Bundled in `fonts/funnel-display/` | Default primary display face; tighten tracking to `-0.07em` (`-0.08em` to `-0.06em`) |
| Dynamic Editorial Display | **Redaction (0, 10, 20, 35, 50, 70, 100)** | Bundled in `fonts/redaction/` | Favor `Redaction 35`–`50` for legible texture; avoid `70`/`100` unless intentional unreadability is necessary; must dynamically shift at least one step clearer and one step more degraded from a semantically matching content state (never a direct font control) |
| Display Serif Alternative | **Bagnard** | Bundled in `fonts/bagnard/` (`sebsan/Bagnard`) | Sculptural carved display serif |
| Pixel / Technical Mono | **Departure Mono**, **Geist Pixel**, **Geist Mono** | Bundled in `fonts/{departure-mono,geist-pixel,geist-mono}/` | Telemetry, quiet status metadata, tables, specs |
| Optional Page Decoration | **Borges** | Bundled in `fonts/borges/` (`collletttivo/borges`) | Optional; lock `-0.08em`; never inline with or behind readable text — isolated page/background decoration only |
| Sparing Accent Only | **Ribes** | Bundled in `fonts/ribes/` (SIL OFL) | Sparing display accents/tags only; never default body text |
| Normal Body & Subtext | **Inter**, **Poppins**, **Buenard** | Bundled in `fonts/{inter,poppins,buenard}/` | Clean readable prose; use **Buenard** when serif body is needed |
