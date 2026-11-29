# Frontend Craft Stack Reference

Use this reference when deciding which library fits a specific UI job or when running targeted design-review passes.

## 1. Design Craft and Review Playbooks

- **Impeccable** (`https://github.com/pbakaus/impeccable`): Surface modes (`Persuade`, `Operate`, `Read`, `Experience`), steering verbs (`bolder`, `quieter`, `distill`, `colorize`, `typeset`, `layout`, `animate`, `delight`, `critique`, `audit`, `polish`, `harden`, `clarify`, `adapt`, `optimize`, `onboard`), `PRODUCT.md` / `DESIGN.md` context files, OKLCH palettes, and deterministic anti-slop checks.
- **Anthropic Frontend Design** (`https://github.com/anthropics/skills`): Plan-first token brief (4-6 named colors, typeface roles, layout sketch) before coding; spend boldness in one place; remove one unneeded accessory before shipping; enforce responsive, accessible, reduced-motion quality floor.

## 2. Styling and Component Systems

| Role | Default Choice | Escape Hatch | When to Switch |
| :--- | :--- | :--- | :--- |
| Utility styling | **Tailwind CSS** (`tailwindlabs/tailwindcss`) | None (pair with CSS custom properties) | Always keep tokens in CSS variables so light/dark theming stays clean |
| Headless accessibility | **Radix UI Primitives** (`radix-ui/primitives`) | None | Never hand-roll focus traps, roving tabindex, or ARIA dialog/menu logic |
| React component layer | **shadcn/ui** (`shadcn-ui/ui`) | **Mantine** (`mantinedev/mantine`) | Switch to Mantine for dense internal/enterprise apps needing 100+ prebuilt hooks, multi-selects, date ranges, and complex forms |
| Non-React / lightweight HTML | **Tailwind CSS** + semantic CSS vars | **daisyUI** (`saadeghi/daisyui`) | Switch to daisyUI for fast themed prototypes or server-rendered HTML without React |

## 3. Interaction Micro-Primitives

- **Sonner** (`emilkowalski/sonner`): Use for transient feedback (save confirmations, undo actions, async `toast.promise` states). Keep copy short and avoid stacking more than 3 visible toasts.
- **Vaul** (`emilkowalski/vaul`): Use for mobile sheets, filter drawers, and contextual actions on narrow viewports instead of centered modals that clip behind mobile keyboards.
- **cmdk** (`dip/cmdk`): Use for `Cmd+K` / `Ctrl+K` command palettes, quick-jump search, and keyboard-driven workflows in `Operate` apps.
- **Magic UI** (`magicuidesign/magicui`): Use at most 1-2 animated signature pieces (for example, a subtle border beam, bento reveal, or dither background) on `Persuade` or `Experience` pages. Respect `prefers-reduced-motion` and skip on `Operate` dashboards.

## 4. Data Visualization and Icons

- **Recharts** (`recharts/recharts`): Default for custom, responsive SVG line, area, bar, and composed charts in React. Always format axes/tooltips clearly and use tabular numerals (`font-variant-numeric: tabular-nums`).
- **Tremor** (`tremorlabs/tremor`): Default for fast analytics dashboards (KPI metric cards, delta badges, sparklines, bar lists) built on Tailwind, Radix, and Recharts.
- **Tabler Icons** (`tabler/tabler-icons`): Default icon set across navigation, actions, and empty states. Standardize size (`16px`/`20px`) and stroke width (`1.75` or `2`) per surface so icons never look mismatched.

## 5. Curated Open-Source Typography Roles

| Role | Fonts | Package / Source | Styling & Guardrails |
| :--- | :--- | :--- | :--- |
| General Headers & Heroes | **Funnel Display** | Bundled in `fonts/funnel-display/` | Default primary display face; tighten tracking to `-0.07em` (`-0.08em` to `-0.06em`) |
| Dynamic Editorial Display | **Redaction (0, 10, 20, 35, 50, 70, 100)** | Bundled in `fonts/redaction/` | Favor `Redaction 35`–`50` for legible texture; avoid `70`/`100` unless intentional unreadability is necessary; must dynamically shift at least one step clearer and one step more degraded from a semantically matching content state (never a direct font control) |
| Display Serif Alternative | **Bagnard** | Bundled in `fonts/bagnard/` (`sebsan/Bagnard`) | Sculptural carved display serif |
| Pixel / Technical Mono | **Departure Mono**, **Geist Pixel**, **Geist Mono** | Bundled in `fonts/{departure-mono,geist-pixel,geist-mono}/` | Telemetry, callouts, schematics, tables, specs |
| Optional Page Decoration | **Borges** | Bundled in `fonts/borges/` (`collletttivo/borges`) | Optional; lock `-0.08em`; never inline with or behind readable text — isolated page/background decoration only |
| Sparing Accent Only | **Ribes** | Bundled in `fonts/ribes/` (SIL OFL) | Sparing display accents/tags only; never default body text |
| Normal Body & Subtext | **Inter**, **Poppins**, **Buenard** | Homebrew `font-inter`, `font-poppins`, `font-buenard`; Google Fonts | Clean readable prose; use **Buenard** when serif body is needed |

## 6. Isolation and Verification

- **Storybook** (`storybookjs/storybook`): Build and verify shared components in isolation across every state (`default`, `hover/focus`, `loading`, `empty`, `error`, `disabled`, `dark`, `light`, and `390px` mobile) before integrating them into complex pages.
