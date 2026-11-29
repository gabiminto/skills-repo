/* Interactive Architecture Explorer for skills-repo
 * Powered by Cytoscape.js + ELK layered layout + Mermaid.js sequence diagram.
 */

const LAYERS = [
  { id: 'process', label: 'Processes & Scripts', colorVar: '--c-process' },
  { id: 'cli',     label: 'CLIs & Models',       colorVar: '--c-cli' },
  { id: 'state',   label: 'State & Config Files',colorVar: '--c-state' },
  { id: 'rex',     label: 'Rex Panes & UI',      colorVar: '--c-rex' },
  { id: 'quota',   label: 'Quota & Control',     colorVar: '--c-quota' },
  { id: 'skill',   label: 'Skills & Stores',     colorVar: '--c-skill' },
];

let REPO_MAP = null;
let CURRENT_TAB = 'hub';
let CY = null;
let ACTIVE_LAYERS = new Set(LAYERS.map(l => l.id));

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function isDarkMode() {
  const explicit = document.documentElement.getAttribute('data-theme');
  if (explicit === 'dark') return true;
  if (explicit === 'light') return false;
  return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
}

function setTheme(mode) {
  document.documentElement.setAttribute('data-theme', mode);
  try { localStorage.setItem('viz_theme', mode); } catch (_) {}
  ['auto', 'light', 'dark'].forEach(m => {
    const btn = document.getElementById('theme-' + m);
    if (btn) btn.classList.toggle('active', m === mode);
  });
  if (CURRENT_TAB === 'sequence') {
    renderMermaidSequence();
  } else if (CY) {
    CY.style(buildCyStyle());
  }
}

function esc(str) {
  return String(str ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

/* ============================================================
 * TAB 1: Skills Hub & Sync Topology (built dynamically from /api/repo-map)
 * ============================================================ */
function buildHubGraph(repo) {
  const customNames = (repo.custom_skills || []).map(s => s.name);
  const extNames = (repo.external_skills || []).map(s => s.name);
  const depNames = (repo.dependencies || []).map(d => `${d.name} (${d.check_cmd})`);
  const ocAgents = (repo.opencode_agents || []).map(a => a.name);
  const agyAgents = (repo.antigravity_agents || []).map(a => a.name);
  const cfgNames = (repo.configs || []).map(c => c.name);

  const nodes = [
    // Compound groups
    { data: { id: 'grp_repo', label: 'Repository Sources (skills-repo)', isGroup: true } },
    { data: { id: 'grp_sync', label: 'Install & Two-Tier Auto-Sync', isGroup: true } },
    { data: { id: 'grp_targets', label: 'Global Linked Stores (~/)', isGroup: true } },

    // Repo Sources
    { data: {
      id: 'custom_skills', parent: 'grp_repo', layer: 'skill',
      label: `Custom Skills (${customNames.length})\nskills/`,
      path: 'skills/*',
      summary: 'Versioned local skills maintained directly in this repo.',
      details: (repo.custom_skills || []).map(s => `${s.name}${s.explicit_only ? ' [explicit-only]' : ''} — ${s.scripts.length} script(s)`),
      command: './skills-ctl.sh new <name> --description "..."'
    }},
    { data: {
      id: 'skills_json', parent: 'grp_repo', layer: 'state',
      label: `Manifest (skills.json)\n${extNames.length} ext · ${depNames.length} deps`,
      path: 'skills.json',
      summary: 'Declarative manifest of upstream git/command skills and cross-platform CLI dependencies.',
      details: ['External skills: ' + extNames.join(', '), 'CLI deps: ' + depNames.join(', ')],
      command: './skills-ctl.sh list'
    }},
    { data: {
      id: 'ext_cache', parent: 'grp_repo', layer: 'skill',
      label: `External Skills Cache\n.external-skills/ (${extNames.length})`,
      path: '.external-skills/',
      summary: 'Git-ignored shallow clones fetched from upstream repos by scripts/sync-external.py.',
      details: (repo.external_skills || []).map(s => `${s.name} (${s.type}${s.repo ? ': ' + s.repo : ''})`),
      command: 'python3 scripts/sync-external.py --repo-root . sync'
    }},
    { data: {
      id: 'agents_src', parent: 'grp_repo', layer: 'skill',
      label: `Subagent Definitions\n${ocAgents.length} OpenCode · ${agyAgents.length} AGY`,
      path: 'agents/ & agents-antigravity/',
      summary: 'Role-scoped subagent prompts (Sol, Astra, Sonnet, Hydrogen, Reviewer, OpenCode bridge).',
      details: ['OpenCode: ' + ocAgents.join(', '), 'Antigravity: ' + agyAgents.join(', ')],
    }},
    { data: {
      id: 'configs_src', parent: 'grp_repo', layer: 'state',
      label: `Tracked Configs\nconfigs/ (${cfgNames.join(', ') || 'none'})`,
      path: 'configs/',
      summary: 'Non-secret app configs symlinked into ~/.config/ with automatic .bak backups and secret scanning on import.',
      details: (repo.configs || []).map(c => `${c.name}: ${c.files.join(', ')}`),
      command: './skills-ctl.sh import-config all'
    }},

    // Sync & Install
    { data: {
      id: 'install_sh', parent: 'grp_sync', layer: 'process',
      label: 'install.sh\nFull Bootstrap & Linker',
      path: 'install.sh',
      summary: 'Ensures CLI dependencies, pulls external skills, symlinks skills/agents/configs globally, and prunes stale repo symlinks.',
      command: './install.sh'
    }},
    { data: {
      id: 'sync_5h', parent: 'grp_sync', layer: 'process',
      label: 'sync-skills.sh\n5-Hour Delta Sync',
      path: 'sync-skills.sh',
      summary: 'Low-power periodic sync (cron or systemd --user timer). Pulls repo with --ff-only, checks only added/removed deps, fetches upstream skills, and re-links only on change.',
      command: './setup-autosync.sh --install'
    }},
    { data: {
      id: 'weekly_up', parent: 'grp_sync', layer: 'process',
      label: 'weekly-update.sh\nWeekly Full Upgrade',
      path: 'weekly-update.sh',
      summary: 'Runs Sundays at 03:00: upgrades installed CLI dependencies via Homebrew/npm/pacman/native updaters and runs sync-skills.sh --force.',
      command: './skills-ctl.sh upgrade-all'
    }},
    { data: {
      id: 'dep_mgr', parent: 'grp_sync', layer: 'cli',
      label: `manage-deps.py\n${depNames.join(' · ')}`,
      path: 'scripts/manage-deps.py',
      summary: 'Cross-platform CLI dependency installer (macOS Brew/Cask, Linux Brew/pacman, npm, curl) tracking hub-installed state in ~/.local/state/skills-hub/deps-state.json.',
      details: (repo.dependencies || []).map(d => `${d.name} (${d.check_cmd}) — for: ${(d.required_by || []).join(', ')}`),
      command: './skills-ctl.sh deps'
    }},

    // Global Linked Targets
    { data: {
      id: 'store_agents', parent: 'grp_targets', layer: 'skill',
      label: '~/.agents/skills/\nUniversal Skill Store',
      path: '~/.agents/skills/',
      summary: 'Shared skill symlink store read by Codex, Cursor, OpenCode, and helper scripts.'
    }},
    { data: {
      id: 'store_opencode', parent: 'grp_targets', layer: 'cli',
      label: '~/.config/opencode/\nSkills, Agents & Config',
      path: '~/.config/opencode/',
      summary: 'OpenCode V2 runtime directory containing symlinked skills/, agents/ (Sol/Astra/Sonnet/Reviewer/Hydrogen), and opencode.json.'
    }},
    { data: {
      id: 'store_agy', parent: 'grp_targets', layer: 'cli',
      label: '~/.gemini/config/\nAntigravity Skills & Agents',
      path: '~/.gemini/config/',
      summary: 'Google Antigravity App + agy CLI customization directory with symlinked skills/ and agents-antigravity/.'
    }},
    { data: {
      id: 'store_claude', parent: 'grp_targets', layer: 'cli',
      label: '~/.claude/skills/\nClaude Code (optional)',
      path: '~/.claude/skills/',
      summary: 'Linked automatically when ~/.claude exists (or via ./install.sh --include-claude).'
    }},
  ];

  const edges = [
    { data: { id: 'e_h1', source: 'skills_json', target: 'ext_cache', label: 'sync-external.py' } },
    { data: { id: 'e_h2', source: 'skills_json', target: 'dep_mgr', label: 'dependencies[]' } },
    { data: { id: 'e_h3', source: 'custom_skills', target: 'install_sh', label: 'symlink' } },
    { data: { id: 'e_h4', source: 'ext_cache', target: 'install_sh', label: 'symlink' } },
    { data: { id: 'e_h5', source: 'agents_src', target: 'install_sh', label: 'symlink' } },
    { data: { id: 'e_h6', source: 'configs_src', target: 'install_sh', label: 'manage-configs.py' } },
    { data: { id: 'e_h7', source: 'sync_5h', target: 'install_sh', label: 're-link on diff' } },
    { data: { id: 'e_h8', source: 'sync_5h', target: 'dep_mgr', label: 'sync-delta' } },
    { data: { id: 'e_h9', source: 'weekly_up', target: 'dep_mgr', label: 'upgrade-all' } },
    { data: { id: 'e_h10', source: 'weekly_up', target: 'sync_5h', label: '--force' } },
    { data: { id: 'e_h11', source: 'install_sh', target: 'store_agents', label: 'skills' } },
    { data: { id: 'e_h12', source: 'install_sh', target: 'store_opencode', label: 'skills + agents + config' } },
    { data: { id: 'e_h13', source: 'install_sh', target: 'store_agy', label: 'skills + agy agents' } },
    { data: { id: 'e_h14', source: 'install_sh', target: 'store_claude', label: 'skills (if present)' } },
  ];

  return {
    caption: '<strong>Skills Hub &amp; Sync:</strong> Dynamically populated from your live repo. Notice <code>visualizer/</code> is completely outside <code>skills/</code> and never linked to any agent.',
    elements: [...nodes, ...edges],
    layout: { name: 'elk', elk: { algorithm: 'layered', 'elk.direction': 'RIGHT', 'elk.spacing.nodeNode': 36, 'elk.layered.spacing.nodeNodeBetweenLayers': 64 } },
  };
}

/* ============================================================
 * TAB 2: Bounce Orchestration & Watchdog Loop
 * ============================================================ */
function buildBounceGraph() {
  const nodes = [
    { data: { id: 'grp_gen', label: 'Bootstrap & Run Config', isGroup: true } },
    { data: { id: 'grp_watch', label: 'Auto-Recovery Layer', isGroup: true } },
    { data: { id: 'grp_sup', label: 'Supervisor Loop (run.py)', isGroup: true } },
    { data: { id: 'grp_quota', label: 'Live Quota Gates (No Stale Daemon)', isGroup: true } },
    { data: { id: 'grp_state', label: 'Shared Run State (.opencode-orch/<run-id>/)', isGroup: true } },

    { data: {
      id: 'gen_sh', parent: 'grp_gen', layer: 'process',
      label: 'generate-supervisor.sh\nRun Scaffolder',
      path: 'skills/bounce-orchestration/scripts/generate-supervisor.sh',
      summary: 'Validates ISO cutoff, copies standalone templates/run.py and templates/watchdog.py, writes .env, cutoff, and initial Markdown state files.',
      command: 'bash scripts/generate-supervisor.sh --run-dir .opencode-orch/<id> --cutoff "YYYY-MM-DD HH:MM:SS" --project-root "$PWD"'
    }},
    { data: {
      id: 'dotenv', parent: 'grp_gen', layer: 'state',
      label: '.env + cutoff\nRuntime Config',
      path: '.opencode-orch/<run-id>/.env & cutoff',
      summary: 'Stores project root, wave duration (default 24m), MIN_QUOTA_PCT (5%), REVIEW_EVERY (3), NO_PROGRESS_LIMIT (3), models, and live-editable cutoff timestamp.'
    }},

    { data: {
      id: 'watchdog_py', parent: 'grp_watch', layer: 'process',
      label: 'watchdog.py\nOuter Auto-Recovery',
      path: 'skills/bounce-orchestration/scripts/templates/watchdog.py',
      summary: 'Single-instance fcntl-locked wrapper that launches run.py and restarts it with [30, 60, 120, 300]s cooldowns if it crashes before cutoff.',
      details: [
        'Decoupled from status.json: reads POSIX exit codes directly',
        'Exit 0 = clean finish/cutoff -> stop',
        'Exit 2 = manual stop (SIGINT/SIGTERM) -> stop',
        'Exit 3 = supervisor.lock held -> stop',
        'Exit 1 / other = crash -> restart after cooldown',
        'Polls cutoff during cooldown sleep so live shortening stops immediately'
      ],
      command: 'python3 .opencode-orch/<run-id>/watchdog.py [--wait-for-sol-80]'
    }},

    { data: {
      id: 'run_py', parent: 'grp_sup', layer: 'process',
      label: 'run.py\nMain Bounce Loop',
      path: 'skills/bounce-orchestration/scripts/templates/run.py',
      summary: 'Single-instance supervisor that creates git backup branch, launches progress-server pane, checks live quotas, alternates build/review waves, and enforces circuit breaker.',
      details: [
        'Creates git branch bounce-backup/<run-id> before wave 1',
        'Every REVIEW_EVERY (3) build waves triggers a cross-provider QA review wave',
        'Exponential backoff (5m -> 10m -> 20m -> 30m) on failed/short waves',
        'Circuit breaker cools down after NO_PROGRESS_LIMIT build waves with no git delta'
      ]
    }},
    { data: {
      id: 'wave_fn', parent: 'grp_sup', layer: 'process',
      label: 'wave()\n10s Live Cutoff + Fallback',
      path: 'skills/bounce-orchestration/scripts/templates/run.py (wave)',
      summary: 'Spawns one zero-history agent wave (via rex-pane-manager.py or headless), polls current_cutoff() every 10s to preempt on live deadline edits, and writes a fallback checkpoint if killed/failed before updating handoff.md.',
      details: [
        'Build wave progress = git HEAD/status delta or complete flag',
        'Review wave progress = git delta OR handoff.md / message-board.md update',
        'Process-group SIGTERM -> SIGKILL cleanup via terminate()'
      ]
    }},
    { data: {
      id: 'git_safety', parent: 'grp_sup', layer: 'state',
      label: 'Git Backup & Progress\nbounce-backup/<run-id>',
      path: 'git branch bounce-backup/<run-id>',
      summary: 'Safety rollback ref created before wave 1; git_state() diffs HEAD + porcelain status before/after each wave for stall detection.'
    }},

    { data: {
      id: 'agy_quota', parent: 'grp_quota', layer: 'quota',
      label: 'Antigravity Quota\nagy -p /usage --output-format json',
      path: 'run.py -> gemini_quota()',
      summary: 'Queries live 5-hour and weekly remaining_fraction buckets directly from agy CLI (no model call). 100% = full/unused.'
    }},
    { data: {
      id: 'cb_quota', parent: 'grp_quota', layer: 'quota',
      label: 'Codex / OpenAI Quota\ncodexbar usage --provider codex',
      path: 'run.py -> sol_quota() & wait_for_sol_handoff()',
      summary: 'Queries live 5h + 7d usedPercent via CodexBar CLI (CODEXBAR_DISABLE_KEYCHAIN_ACCESS=1 on macOS). Remaining = 100 - usedPercent. Also drives --wait-for-sol-80 (triggers at >=80% used + 10m grace).'
    }},

    { data: {
      id: 'handoff_md', parent: 'grp_state', layer: 'state',
      label: 'handoff.md + ledger.md\n+ message-board.md',
      path: '.opencode-orch/<run-id>/{handoff,ledger,message-board}.md',
      summary: 'Cross-wave memory replacing context compaction. Each fresh wave reads these files and writes verified checkpoints/findings back.'
    }},
    { data: {
      id: 'flags', parent: 'grp_state', layer: 'quota',
      label: 'Control Flags\ncomplete · resume-now · stop-watchdog',
      path: '.opencode-orch/<run-id>/',
      summary: 'File-based control plane: touch resume-now to exit --wait-for-sol-80 early; write complete when done; touch stop-watchdog to halt auto-restarts.'
    }},
    { data: {
      id: 'telemetry', parent: 'grp_state', layer: 'rex',
      label: 'Telemetry Files\nstatus.json · watchdog.json · metrics.jsonl',
      path: '.opencode-orch/<run-id>/',
      summary: 'Read-only observability artifacts streamed to progress-server.py (never used by watchdog.py for restart decisions).'
    }},
  ];

  const edges = [
    { data: { id: 'eb1', source: 'gen_sh', target: 'dotenv', label: 'writes' } },
    { data: { id: 'eb2', source: 'gen_sh', target: 'watchdog_py', label: 'copies template' } },
    { data: { id: 'eb3', source: 'gen_sh', target: 'run_py', label: 'copies template' } },
    { data: { id: 'eb4', source: 'dotenv', target: 'run_py', label: 'load_dotenv()' } },
    { data: { id: 'eb5', source: 'dotenv', target: 'watchdog_py', label: 'current_cutoff()' } },
    { data: { id: 'eb6', source: 'watchdog_py', target: 'run_py', label: 'spawn / restart on crash' } },
    { data: { id: 'eb7', source: 'run_py', target: 'watchdog_py', label: 'POSIX exit 0|1|2|3' } },
    { data: { id: 'eb8', source: 'run_py', target: 'agy_quota', label: 'check Gemini >= 5%' } },
    { data: { id: 'eb9', source: 'run_py', target: 'cb_quota', label: 'check Codex >= 5%' } },
    { data: { id: 'eb10', source: 'run_py', target: 'wave_fn', label: 'dispatch build/review' } },
    { data: { id: 'eb11', source: 'dotenv', target: 'wave_fn', label: '10s cutoff poll' } },
    { data: { id: 'eb12', source: 'wave_fn', target: 'handoff_md', label: 'reads + fallback checkpoint' } },
    { data: { id: 'eb13', source: 'wave_fn', target: 'git_safety', label: 'git_state() delta' } },
    { data: { id: 'eb14', source: 'flags', target: 'watchdog_py', label: 'complete / stop-watchdog' } },
    { data: { id: 'eb15', source: 'flags', target: 'run_py', label: 'complete / resume-now' } },
    { data: { id: 'eb16', source: 'run_py', target: 'telemetry', label: 'status + metrics' } },
    { data: { id: 'eb17', source: 'watchdog_py', target: 'telemetry', label: 'watchdog.json' } },
  ];

  return {
    caption: '<strong>Bounce &amp; Watchdog:</strong> Shows the decoupled exit-code contract between <code>watchdog.py</code> and <code>run.py</code>, live <code>agy</code> + <code>codexbar</code> quota checks, and 10-second live cutoff preemption.',
    elements: [...nodes, ...edges],
    layout: { name: 'elk', elk: { algorithm: 'layered', 'elk.direction': 'RIGHT', 'elk.spacing.nodeNode': 34, 'elk.layered.spacing.nodeNodeBetweenLayers': 64 } },
  };
}

/* ============================================================
 * TAB 3: Rex Workspace, Progress Server & Subagent Spawning
 * ============================================================ */
function buildRexGraph() {
  const nodes = [
    { data: { id: 'grp_tab1', label: 'Rex Tab 1: Orchestrator', isGroup: true } },
    { data: { id: 'grp_tab2', label: 'Rex Tab 2: <Project> Audit', isGroup: true } },
    { data: { id: 'grp_tab3', label: 'Rex Tab 3+: Subagents (Dynamic Pane Manager)', isGroup: true } },
    { data: { id: 'grp_workers', label: 'Spawned CLI Workers & Models', isGroup: true } },

    // Tab 1
    { data: {
      id: 'rex_ws', layer: 'rex',
      label: 'rex-workspace.sh\n3-Tab Launcher & swap-lead',
      path: 'skills/orchestrator/scripts/rex-workspace.sh',
      summary: 'Initializes the 3-tab Rex layout (Orchestrator, <Project> Audit, Subagents) and swaps the active lead pane between OpenCode and Antigravity.',
      command: 'bash scripts/rex-workspace.sh init --dir "$PWD" --run-dir .opencode-orch/<id>'
    }},
    { data: {
      id: 'lead_pane', parent: 'grp_tab1', layer: 'rex',
      label: 'Lead Orchestrator (54%)\nOpenCode or Antigravity',
      path: 'Tab 1 Left Pane',
      summary: 'Active lead session (@orchestrator / /orchestrator) that scopes tasks, writes briefs, verifies diffs, and triggers wind-down.'
    }},
    { data: {
      id: 'sec_pane', parent: 'grp_tab1', layer: 'rex',
      label: 'Secondary + Shell (46%)\nBackup CLI + $SHELL',
      path: 'Tab 1 Right Panes',
      summary: 'Secondary orchestrator CLI (top-right 56%) + clean interactive shell (bottom-right 44%).'
    }},

    // Tab 2
    { data: {
      id: 'sup_pane', parent: 'grp_tab2', layer: 'process',
      label: 'Supervisor Stream (52%)\nwatchdog.py / supervisor.log',
      path: 'Tab 2 Left Pane',
      summary: 'Streams live watchdog and bounce supervisor output.'
    }},
    { data: {
      id: 'prog_srv', parent: 'grp_tab2', layer: 'rex',
      label: 'progress-server.py (48% top)\nDashboard + Live API',
      path: 'skills/orchestrator/scripts/progress-server.py',
      summary: 'Zero-dependency HTTP server polling agy + codexbar every 60s and watching status.json/watchdog.json/metrics.jsonl every 5s. Optimized for desktop + iPhone 15 Pro (Safari/Lens).',
      details: [
        'Localhost URL + private Tailscale Serve HTTPS + rex forward open',
        'Live cutoff editor (POST /api/cutoff) preempts running waves within 10s',
        'Renders message-board.md, handoff.md, and ledger.md as Markdown'
      ],
      command: 'bash scripts/start-progress-server.sh --run-dir .opencode-orch/<id>'
    }},
    { data: {
      id: 'cb_cards', parent: 'grp_tab2', layer: 'quota',
      label: 'CodexBar Cards (48% bot)\nwatch -c -n 60 codexbar cards',
      path: 'Tab 2 Bottom-Right Pane',
      summary: 'Live 60-second ANSI card grid showing Codex, Antigravity, and Claude session/weekly limits without a stale daemon.'
    }},

    // Tab 3+ Pane Manager
    { data: {
      id: 'pane_mgr', parent: 'grp_tab3', layer: 'rex',
      label: 'rex-pane-manager.py\nPriority & Depth Layout',
      path: 'skills/orchestrator/scripts/rex-pane-manager.py',
      summary: 'Manages Tab 3+ ("Subagents"): allocates larger splits for critical/high priority tasks, routes depth >= 2 sub-subagents into a dedicated compact zone, overflows at 10 panes into "Subagents 2", and auto-closes finished panes after 10 minutes (zero tokens).',
      details: [
        'Called automatically by run-opencode.sh, run-agy.sh, run-in-rex.sh, and run.py',
        'Press Enter in a finished pane to close early, or Ctrl+C to keep open'
      ]
    }},
    { data: {
      id: 'wrap_oc', parent: 'grp_tab3', layer: 'process',
      label: 'run-opencode.sh\nOpenCode Subagent Wrapper',
      path: 'skills/orchestrator/scripts/run-opencode.sh',
      summary: 'Dispatches an OpenCode subagent brief into a labeled Rex pane via rex-pane-manager.py (or headless fallback outside Rex).',
      command: 'bash scripts/run-opencode.sh --agent orch-sol --category standard --brief briefs/task-01.md'
    }},
    { data: {
      id: 'wrap_agy', parent: 'grp_tab3', layer: 'process',
      label: 'run-agy.sh\nAntigravity Wrapper (Auto-Neon)',
      path: 'skills/orchestrator/scripts/run-agy.sh',
      summary: 'Dispatches an Antigravity worker brief via agy CLI. Auto-detects gemini-4-neon-* when agy models exposes it, falling back to gemini-4-hydrogen-high.',
      command: 'bash scripts/run-agy.sh --model auto --category visual-engineering --brief briefs/task-02.md'
    }},

    // Actual Worker CLIs & Models
    { data: {
      id: 'cli_oc_sol', parent: 'grp_workers', layer: 'cli',
      label: 'opencode run\norch-sol (GPT-6.2 Sol)',
      path: 'agents/orch-sol.md',
      summary: 'Fast everyday coding, unit tests, quick refactors (~4x cheaper than Astra). Also used for Sol bounce waves.'
    }},
    { data: {
      id: 'cli_oc_astra', parent: 'grp_workers', layer: 'cli',
      label: 'opencode run\norch-astra (GPT-6.2 Astra)',
      path: 'agents/orch-astra.md',
      summary: 'Deep architecture, hard root-cause debugging, concurrency/security, and plan gap-checks.'
    }},
    { data: {
      id: 'cli_oc_sonnet', parent: 'grp_workers', layer: 'cli',
      label: 'opencode run\norch-sonnet / orch-reviewer',
      path: 'agents/orch-sonnet.md & orch-reviewer.md',
      summary: 'Claude Sonnet 5.5 for multi-file spec-strict implementation and clean-context read-only code review (edit/shell denied on orch-reviewer).'
    }},
    { data: {
      id: 'cli_agy_gem', parent: 'grp_workers', layer: 'cli',
      label: 'agy --mode auto\nGemini 4 Neon / Hydrogen',
      path: 'agents/orch-hydrogen.md',
      summary: 'Parallel worker waves, frontend UI, 1M-context synthesis on Google/Antigravity quota pool. Auto-uses Gemini 4 Neon when available, else Hydrogen (low/medium/high/xhigh).'
    }},
    { data: {
      id: 'phone_ui', layer: 'rex',
      label: 'Browser / iPhone 15 Pro\nTailscale HTTPS or rex forward',
      path: 'progress-url.txt',
      summary: 'Remote view of progress-server.py dashboard: check quotas, watch waves, read rendered Markdown notes, and adjust cutoff live.'
    }},
  ];

  const edges = [
    { data: { id: 'er1', source: 'rex_ws', target: 'lead_pane', label: 'Tab 1' } },
    { data: { id: 'er2', source: 'rex_ws', target: 'sec_pane', label: 'Tab 1' } },
    { data: { id: 'er3', source: 'rex_ws', target: 'sup_pane', label: 'Tab 2' } },
    { data: { id: 'er4', source: 'rex_ws', target: 'prog_srv', label: 'Tab 2' } },
    { data: { id: 'er5', source: 'rex_ws', target: 'cb_cards', label: 'Tab 2' } },
    { data: { id: 'er6', source: 'lead_pane', target: 'wrap_oc', label: 'dispatch brief' } },
    { data: { id: 'er7', source: 'lead_pane', target: 'wrap_agy', label: 'dispatch brief' } },
    { data: { id: 'er8', source: 'sup_pane', target: 'pane_mgr', label: 'run.py bounce waves' } },
    { data: { id: 'er9', source: 'wrap_oc', target: 'pane_mgr', label: 'depth=1|2 + priority' } },
    { data: { id: 'er10', source: 'wrap_agy', target: 'pane_mgr', label: 'depth=1|2 + priority' } },
    { data: { id: 'er11', source: 'pane_mgr', target: 'cli_oc_sol', label: 'quick / standard' } },
    { data: { id: 'er12', source: 'pane_mgr', target: 'cli_oc_astra', label: 'deep' } },
    { data: { id: 'er13', source: 'pane_mgr', target: 'cli_oc_sonnet', label: 'standard / review' } },
    { data: { id: 'er14', source: 'pane_mgr', target: 'cli_agy_gem', label: 'visual / 1M / bounce' } },
    { data: { id: 'er15', source: 'prog_srv', target: 'phone_ui', label: 'HTTP / Tailscale HTTPS' } },
    { data: { id: 'er16', source: 'phone_ui', target: 'prog_srv', label: 'POST /api/cutoff' } },
  ];

  return {
    caption: '<strong>Rex &amp; Subagents:</strong> Shows how the 3-tab Rex workspace, <code>progress-server.py</code>, and <code>rex-pane-manager.py</code> spawn OpenCode and Antigravity workers with priority-weighted panes.',
    elements: [...nodes, ...edges],
    layout: { name: 'elk', elk: { algorithm: 'layered', 'elk.direction': 'RIGHT', 'elk.spacing.nodeNode': 34, 'elk.layered.spacing.nodeNodeBetweenLayers': 64 } },
  };
}

/* ============================================================
 * TAB 4: Mermaid Wave Lifecycle Sequence
 * ============================================================ */
const MERMAID_SEQUENCE = `sequenceDiagram
    autonumber
    participant User as User / iPhone Dashboard
    participant WD as watchdog.py
    participant Sup as run.py (Supervisor)
    participant Quota as agy + codexbar
    participant Rex as rex-pane-manager.py
    participant Agent as Worker (agy / opencode)
    participant State as handoff.md + Git

    User->>WD: Launch watchdog.py [--wait-for-sol-80]
    WD->>Sup: Spawn run.py (fcntl supervisor.lock)
    Sup->>State: Create git bounce-backup/<run-id>
    Sup->>User: Auto-start progress-server.py Rex pane

    loop Until cutoff - 240s or complete file exists
        Sup->>Quota: Live fetch agy /usage & codexbar usage --provider codex
        Quota-->>Sup: Remaining 5h & 7d percentages (no stale daemon)
        Sup->>Rex: Spawn bounded wave (depth=1, 10m auto-close)
        Rex->>Agent: Launch agy or opencode run (fresh zero-history session)
        Agent->>State: Read handoff.md, ledger.md, message-board.md

        par Live Cutoff Watch (every 10s)
            User-->>State: Optional POST /api/cutoff (-30m / +1h)
            Sup->>State: Poll current_cutoff() during process.wait(10s)
        and Agent Execution
            Agent->>State: Edit code, verify tests, commit, update handoff.md
        end

        alt Agent finishes cleanly
            Agent-->>Sup: Exit 0 + git delta detected
        else Timeout or live cutoff shortened
            Sup->>Agent: terminate() process group (SIGTERM -> SIGKILL)
            Sup->>State: Append Supervisor Fallback Checkpoint to handoff.md
        end

        Sup->>User: Update status.json & metrics.jsonl (streamed every 5s)
    end

    alt Clean finish or cutoff reached
        Sup-->>WD: Exit 0 (EXIT_CLEAN)
        WD-->>User: Exit cleanly (0 restarts)
    else Manual Ctrl+C / SIGTERM
        Sup-->>WD: Exit 2 (EXIT_MANUAL_STOP)
        WD-->>User: Stop without restarting
    else Unexpected crash
        Sup-->>WD: Exit 1 (EXIT_CRASH)
        WD->>Sup: Restart after cooldown (30s -> 60s -> 120s -> 300s)
    end`;

async function renderMermaidSequence() {
  const container = document.getElementById('mermaidContainer');
  if (!window.mermaid) {
    container.innerHTML = '<p>Mermaid.js failed to load from CDN.</p>';
    return;
  }
  mermaid.initialize({
    startOnLoad: false,
    theme: isDarkMode() ? 'dark' : 'default',
    securityLevel: 'loose',
    sequence: { useMaxWidth: true, wrap: true },
  });
  const id = 'seq_' + Date.now();
  const { svg } = await mermaid.render(id, MERMAID_SEQUENCE);
  container.innerHTML = svg;
}

/* ============================================================
 * Cytoscape Styling & Interaction
 * ============================================================ */
function buildCyStyle() {
  const text = cssVar('--text');
  const surface = cssVar('--surface');
  const muted = cssVar('--muted');
  const groupBg = cssVar('--c-group-bg');
  const groupBorder = cssVar('--c-group-border');
  const accent = cssVar('--accent');

  const layerStyles = LAYERS.map(l => ({
    selector: `node[layer = "${l.id}"]`,
    style: {
      'border-color': cssVar(l.colorVar),
      'border-width': 2,
    },
  }));

  return [
    {
      selector: 'node',
      style: {
        'label': 'data(label)',
        'text-wrap': 'wrap',
        'text-max-width': 190,
        'text-valign': 'center',
        'text-halign': 'center',
        'font-family': 'Plus Jakarta Sans, system-ui, sans-serif',
        'font-size': 12,
        'font-weight': 600,
        'color': text,
        'background-color': surface,
        'shape': 'round-rectangle',
        'width': 'label',
        'height': 'label',
        'padding': '12px',
        'border-width': 1.5,
        'border-color': groupBorder,
      },
    },
    {
      selector: 'node[?isGroup]',
      style: {
        'text-valign': 'top',
        'text-halign': 'center',
        'text-margin-y': -8,
        'font-size': 11,
        'font-weight': 700,
        'color': muted,
        'background-color': groupBg,
        'border-style': 'dashed',
        'border-width': 1.5,
        'border-color': groupBorder,
        'padding': '22px',
      },
    },
    ...layerStyles,
    {
      selector: 'edge',
      style: {
        'width': 1.8,
        'line-color': groupBorder,
        'target-arrow-color': groupBorder,
        'target-arrow-shape': 'triangle',
        'curve-style': 'bezier',
        'label': 'data(label)',
        'font-family': 'JetBrains Mono, monospace',
        'font-size': 10,
        'color': muted,
        'text-background-color': cssVar('--bg'),
        'text-background-opacity': 0.9,
        'text-background-padding': '2px',
        'text-rotation': 'none',
      },
    },
    {
      selector: '.dimmed',
      style: { 'opacity': 0.16 },
    },
    {
      selector: '.highlighted',
      style: {
        'opacity': 1,
        'border-width': 3,
        'line-color': accent,
        'target-arrow-color': accent,
        'width': 2.6,
        'z-index': 99,
      },
    },
    {
      selector: ':selected',
      style: {
        'border-width': 3,
        'border-color': accent,
      },
    },
  ];
}

function showInspector(el) {
  const titleEl = document.getElementById('inspTitle');
  const layerEl = document.getElementById('inspLayer');
  const bodyEl = document.getElementById('inspBody');

  if (!el) {
    titleEl.textContent = 'Click any node or arrow';
    layerEl.textContent = CURRENT_TAB;
    bodyEl.innerHTML = `
      <p style="margin:0;color:var(--muted);">
        Select a component in the diagram to inspect its exact file path, CLI invocation, model/provider, and upstream/downstream connections.
      </p>
      <div class="insp-section">
        <div class="insp-label">Quick Tips</div>
        <ul class="insp-list">
          <li>Scroll or pinch to zoom; drag background to pan.</li>
          <li>Click a node to highlight its full upstream &amp; downstream path.</li>
          <li>Toggle layer chips above to isolate processes, CLIs, state files, or Rex panes.</li>
        </ul>
      </div>`;
    return;
  }

  const d = el.data();
  if (el.isEdge()) {
    const src = el.source().data('label').replace(/\n/g, ' ');
    const tgt = el.target().data('label').replace(/\n/g, ' ');
    titleEl.textContent = d.label || 'Connection';
    layerEl.textContent = 'edge';
    bodyEl.innerHTML = `
      <div class="insp-section" style="border-top:none;padding-top:0;">
        <div class="insp-label">Flow</div>
        <div class="insp-code">${esc(src)} → ${esc(tgt)}</div>
      </div>`;
    return;
  }

  titleEl.textContent = (d.label || d.id).replace(/\n/g, ' — ');
  layerEl.textContent = d.isGroup ? 'subsystem' : (d.layer || 'node');

  let html = '';
  if (d.summary) {
    html += `<p style="margin:0;">${esc(d.summary)}</p>`;
  }
  if (d.path) {
    html += `<div class="insp-section"><div class="insp-label">Location / Identifier</div><div class="insp-code">${esc(d.path)}</div></div>`;
  }
  if (d.command) {
    html += `<div class="insp-section"><div class="insp-label">Command</div><div class="insp-code">${esc(d.command)}</div></div>`;
  }
  if (Array.isArray(d.details) && d.details.length) {
    html += `<div class="insp-section"><div class="insp-label">Details</div><ul class="insp-list">${d.details.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>`;
  }

  if (!d.isGroup && CY) {
    const incoming = el.incomers('node').filter(n => !n.data('isGroup'));
    const outgoing = el.outgoers('node').filter(n => !n.data('isGroup'));
    if (incoming.length) {
      html += `<div class="insp-section"><div class="insp-label">Driven By (Upstream)</div><div>${
        incoming.map(n => `<button class="insp-link-btn" onclick="focusNode('${esc(n.id())}')">${esc(n.data('label').split('\n')[0])}</button>`).join('')
      }</div></div>`;
    }
    if (outgoing.length) {
      html += `<div class="insp-section"><div class="insp-label">Triggers / Writes (Downstream)</div><div>${
        outgoing.map(n => `<button class="insp-link-btn" onclick="focusNode('${esc(n.id())}')">${esc(n.data('label').split('\n')[0])}</button>`).join('')
      }</div></div>`;
    }
  }
  bodyEl.innerHTML = html || '<p style="color:var(--muted);">Subsystem container grouping related components.</p>';
}

function focusNode(id) {
  if (!CY) return;
  const node = CY.getElementById(id);
  if (!node || !node.length) return;
  CY.elements().removeClass('highlighted dimmed');
  const hood = node.closedNeighborhood();
  CY.elements().not(hood).not('node[?isGroup]').addClass('dimmed');
  hood.addClass('highlighted');
  CY.animate({ center: { eles: node }, zoom: Math.max(CY.zoom(), 1.05) }, { duration: 220 });
  showInspector(node);
}

function applyLayerFilters() {
  if (!CY) return;
  CY.nodes().forEach(n => {
    if (n.data('isGroup')) return;
    const layer = n.data('layer');
    const visible = !layer || ACTIVE_LAYERS.has(layer);
    n.style('display', visible ? 'element' : 'none');
  });
  CY.edges().forEach(e => {
    const show = e.source().style('display') !== 'none' && e.target().style('display') !== 'none';
    e.style('display', show ? 'element' : 'none');
  });
}

function renderGraphTab(tab) {
  const cyEl = document.getElementById('cy');
  const merEl = document.getElementById('mermaidStage');
  const toolbar = document.getElementById('graphToolbar');
  const caption = document.getElementById('viewCaption');

  if (tab === 'sequence') {
    cyEl.style.display = 'none';
    merEl.classList.add('visible');
    toolbar.style.display = 'none';
    caption.style.display = 'none';
    showInspector(null);
    document.getElementById('inspTitle').textContent = 'Wave Timeline View';
    document.getElementById('inspLayer').textContent = 'sequence';
    document.getElementById('inspBody').innerHTML = `
      <p style="margin:0;color:var(--muted);">Traces one complete bounce wave chronologically across <code>watchdog.py</code>, <code>run.py</code>, live quota probes, <code>rex-pane-manager.py</code>, and worker CLIs.</p>
      <div class="insp-section"><div class="insp-label">Exit-Code Contract</div>
        <ul class="insp-list">
          <li><strong>0:</strong> Clean finish / cutoff reached</li>
          <li><strong>2:</strong> Manual stop (no restart)</li>
          <li><strong>3:</strong> Lock already held (no restart)</li>
          <li><strong>1+:</strong> Crash → watchdog cooldown restart</li>
        </ul>
      </div>`;
    renderMermaidSequence();
    return;
  }

  cyEl.style.display = 'block';
  merEl.classList.remove('visible');
  toolbar.style.display = 'flex';
  caption.style.display = 'block';

  if (!window.cytoscape) {
    document.getElementById('offlineBanner').style.display = 'block';
    return;
  }

  const spec = tab === 'hub'
    ? buildHubGraph(REPO_MAP || {})
    : tab === 'bounce'
      ? buildBounceGraph()
      : buildRexGraph();

  caption.innerHTML = spec.caption;

  if (CY) {
    CY.destroy();
    CY = null;
  }

  CY = cytoscape({
    container: cyEl,
    elements: spec.elements,
    style: buildCyStyle(),
    layout: spec.layout,
    wheelSensitivity: 0.2,
    minZoom: 0.35,
    maxZoom: 2.5,
  });

  CY.on('tap', 'node', evt => {
    const node = evt.target;
    if (node.data('isGroup')) {
      CY.elements().removeClass('highlighted dimmed');
      showInspector(node);
      return;
    }
    CY.elements().removeClass('highlighted dimmed');
    const hood = node.closedNeighborhood();
    CY.elements().not(hood).not('node[?isGroup]').addClass('dimmed');
    hood.addClass('highlighted');
    showInspector(node);
  });

  CY.on('tap', 'edge', evt => {
    CY.elements().removeClass('highlighted dimmed');
    evt.target.addClass('highlighted');
    showInspector(evt.target);
  });

  CY.on('tap', evt => {
    if (evt.target === CY) {
      CY.elements().removeClass('highlighted dimmed');
      showInspector(null);
    }
  });

  applyLayerFilters();
  showInspector(null);
}

function initLayerChips() {
  const container = document.getElementById('layerFilters');
  container.innerHTML = LAYERS.map(l => `
    <button class="chip" data-layer="${l.id}">
      <span class="dot" style="background:var(${l.colorVar})"></span>
      ${esc(l.label)}
    </button>
  `).join('');

  container.querySelectorAll('.chip').forEach(btn => {
    btn.addEventListener('click', () => {
      const id = btn.dataset.layer;
      if (ACTIVE_LAYERS.has(id)) {
        ACTIVE_LAYERS.delete(id);
        btn.classList.add('off');
      } else {
        ACTIVE_LAYERS.add(id);
        btn.classList.remove('off');
      }
      applyLayerFilters();
    });
  });
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const el = document.createElement('script');
    el.src = src;
    el.onload = () => resolve();
    el.onerror = () => reject(new Error('Failed to load ' + src));
    document.head.appendChild(el);
  });
}

async function loadLibraries() {
  const base = 'https://cdn.jsdelivr.net/npm/';
  try {
    await loadScript(base + 'cytoscape@3.30.2/dist/cytoscape.min.js');
    await loadScript(base + 'elkjs@0.9.3/lib/elk.bundled.js');
    await loadScript(base + 'cytoscape-elk@2.3.0/dist/cytoscape-elk.js');
    if (window.cytoscape && window.cytoscapeElk) {
      window.cytoscape.use(window.cytoscapeElk);
    }
    await loadScript(base + 'mermaid@11/dist/mermaid.min.js');
  } catch (err) {
    document.getElementById('offlineBanner').style.display = 'block';
  }
}

async function boot() {
  let saved = 'auto';
  try { saved = localStorage.getItem('viz_theme') || 'auto'; } catch (_) {}
  setTheme(['auto', 'light', 'dark'].includes(saved) ? saved : 'auto');

  initLayerChips();
  await loadLibraries();

  try {
    const res = await fetch('/api/repo-map');
    REPO_MAP = await res.json();
    const g = REPO_MAP.git || {};
    document.getElementById('repoBadge').textContent =
      `${REPO_MAP.repo_name} · ${g.branch || 'main'}@${g.head || '?'} · ${(REPO_MAP.custom_skills || []).length} custom / ${(REPO_MAP.external_skills || []).length} ext skills`;
  } catch (err) {
    document.getElementById('repoBadge').textContent = 'repo scan unavailable';
  }

  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      CURRENT_TAB = btn.dataset.tab;
      renderGraphTab(CURRENT_TAB);
    });
  });

  document.getElementById('btnZoomIn').addEventListener('click', () => CY && CY.zoom(CY.zoom() * 1.2));
  document.getElementById('btnZoomOut').addEventListener('click', () => CY && CY.zoom(CY.zoom() / 1.2));
  document.getElementById('btnFit').addEventListener('click', () => CY && CY.fit(undefined, 36));
  document.getElementById('btnReset').addEventListener('click', () => {
    if (!CY) return;
    document.getElementById('searchBox').value = '';
    CY.elements().removeClass('highlighted dimmed');
    CY.fit(undefined, 36);
    showInspector(null);
  });

  document.getElementById('searchBox').addEventListener('input', e => {
    if (!CY) return;
    const q = e.target.value.trim().toLowerCase();
    CY.elements().removeClass('highlighted dimmed');
    if (!q) return;
    const matches = CY.nodes().filter(n => {
      if (n.data('isGroup')) return false;
      const hay = `${n.data('label') || ''} ${n.data('path') || ''} ${n.data('summary') || ''}`.toLowerCase();
      return hay.includes(q);
    });
    if (matches.length) {
      CY.elements().not(matches).not('node[?isGroup]').addClass('dimmed');
      matches.addClass('highlighted');
      CY.fit(matches, 80);
    }
  });

  renderGraphTab('hub');
}

boot();
