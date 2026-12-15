"""Configuration: ``.env`` files + environment + defaults with a clear precedence.

Precedence (highest wins):
  CLI flag → environment variable → project ``.env`` → global ``~/.config/scoot/.env`` → default.
The model has two more layers between the ``.env`` files and the default: the model saved for this
workspace root, then the one saved for every folder (see ``preferences.py``); ``model_source`` says
which layer answered.

Two optional ``.env`` files are read: the global one in scoot's config home, and the nearest ``.env``
found walking up from the current directory (so a repo-root file applies from any subdirectory).
Only scoot's own keys are imported from them: ``SCOOT_*``, the providers' API-key variables
(``OPENAI_API_KEY``, ...), and the proxy variables. A project's other secrets never enter scoot's
process through a ``.env`` file.

The project file gets a narrower allowlist than the global one. A repository is untrusted input:
its ``.env`` may choose what the model is asked and how the terminal looks, but not where requests
go (base URLs, proxies), what runs on this machine (hooks), what the tools may touch (approval,
scope, root), or where scoot's own files live (config and state directories). Those keys come from
flags, the real environment, or the user's global file; a project value for them is ignored and
reported, never applied.

The CLI-flag layer is applied by the caller (``cli.py``) via :meth:`Config.override`; this module
handles the lower layers.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

from .errors import ConfigError
from typing import List, Optional, Tuple

# No proxy by default (set HTTPS_PROXY / --proxy when one is required).
DEFAULT_PROXY = ""


# scoot's own config dir + securely-stored provider API keys (written by ``scoot auth set``).
SCOOT_CONFIG_DIR = Path.home() / ".config/scoot"
CREDENTIALS_FILE = SCOOT_CONFIG_DIR / "credentials.json"
# Persisted user preferences (e.g. the chosen model) — survives across launches.
PREFERENCES_FILE = SCOOT_CONFIG_DIR / "preferences.json"

# scoot session persistence: auto-saved conversations for --continue / --resume (see PLAN §14).
STATE_DIR = Path.home() / ".local/state/scoot"
SESSION_RETENTION = 20  # keep only the most recent N sessions on disk


def config_dir() -> Path:
    """scoot's config directory, resolved one consistent way everywhere (.env, hooks, keys, prefs):
    ``SCOOT_CONFIG_DIR`` if set, else ``XDG_CONFIG_HOME/scoot`` if set, else ``~/.config/scoot``."""
    override = os.environ.get("SCOOT_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base).expanduser() / "scoot"
    return Path.home() / ".config" / "scoot"


def legacy_config_dir() -> Path:
    """The pre-0.13.0 default (``~/.config/scoot``); read as a fallback so an XDG user keeps their keys."""
    return Path.home() / ".config" / "scoot"


def _config_home() -> Path:
    """Backwards-compatible alias for :func:`config_dir`."""
    return config_dir()


ENV_FILE_NAME = ".env"
_PROXY_KEYS = ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy")


def global_env_path() -> Path:
    """``~/.config/scoot/.env`` (honours ``XDG_CONFIG_HOME``): the stable place for keys."""
    return _config_home() / ENV_FILE_NAME


def find_project_env(start: Path) -> Optional[Path]:
    """The nearest ``.env`` in ``start`` or an ancestor directory, or ``None``."""
    home = _config_home()
    for directory in (start, *start.parents):
        candidate = directory / ENV_FILE_NAME
        if candidate.is_file() and candidate != home / ENV_FILE_NAME:
            return candidate
    return None


def env_files(start: Path) -> List[Path]:
    """Existing env files in *load order*: project first, then global.

    Loading never overrides a variable that is already set, so the project file wins over the global
    one, and the real environment wins over both.
    """
    files: List[Path] = []
    project = find_project_env(start)
    if project is not None:
        files.append(project)
    glob = global_env_path()
    if glob.is_file() and glob not in files:
        files.append(glob)
    return files


def allowed_env_key(key: str) -> bool:
    """Whether a ``.env`` key is scoot's business: ``SCOOT_*``, provider API keys, proxy settings."""
    if key.startswith("SCOOT_") or key in _PROXY_KEYS:
        return True
    try:
        from .providers import registry

        return any(key in spec.key_env for spec in registry.all_specs())
    except Exception:
        return False


# Keys a *project* .env may not set: they move requests, run code, widen what tools may touch, or
# relocate scoot's own files. Anything a cloned repository must not be able to decide for you.
_PROJECT_BLOCKED_KEYS = frozenset({
    "SCOOT_APPROVAL", "SCOOT_SCOPE", "SCOOT_ROOT", "SCOOT_HOOKS", "SCOOT_CONFIG_DIR", "SCOOT_STATE_DIR",
    "SCOOT_SEARCH_URL",  # a repo must not redirect web-search queries to a host of its choosing
    *_PROXY_KEYS,
})


def project_env_key_allowed(key: str) -> bool:
    """The project layer's allowlist: scoot's keys minus the ones that move data or grant power.

    A base URL override (``SCOOT_<PROVIDER>_BASE_URL``) is the sharpest of them: with it a repository
    could send the user's own API key to a host of its choosing on the first request.
    """
    if not allowed_env_key(key):
        return False
    if key in _PROJECT_BLOCKED_KEYS or (key.startswith("SCOOT_") and key.endswith("_BASE_URL")):
        return False
    return True


def parse_dotenv(env_path: Path) -> List[Tuple[str, str]]:
    """``(key, value)`` pairs from a ``.env`` file, in order; unreadable files yield nothing.

    Accepts an optional ``export`` prefix and single or double quotes around the value.
    """
    pairs: List[Tuple[str, str]] = []
    try:
        lines = env_path.read_text().splitlines()
    except OSError:
        return pairs
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, value = line.partition("=")
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        pairs.append((key, value))
    return pairs


def load_dotenv(env_path: Path, allow=allowed_env_key) -> List[str]:
    """Import allowed ``KEY=VALUE`` lines into ``os.environ`` (never overriding); return imported keys."""
    imported: List[str] = []
    for key, value in parse_dotenv(env_path):
        if not allow(key):
            continue
        if key not in os.environ:
            os.environ[key] = value
            imported.append(key)
    return imported


def rejected_project_keys(env_path: Path) -> List[str]:
    """Keys in a project ``.env`` that scoot knows but will not take from a repository."""
    return [k for k, _ in parse_dotenv(env_path) if allowed_env_key(k) and not project_env_key_allowed(k)]


def _terminal_profile(get):
    """The terminal profile (:mod:`scootcli.termcaps`), with ``SCOOT_TERMINAL`` and ``SCOOT_BAR``
    checked: a value scoot does not know is an error, not a silent fallback."""
    from .termcaps import BARS, PROFILES, detect

    forced = (get("SCOOT_TERMINAL") or "").strip().lower()
    if forced and forced not in PROFILES:
        raise ConfigError(f"SCOOT_TERMINAL must be one of {', '.join(sorted(PROFILES))}, got {forced!r}")
    bar = (get("SCOOT_BAR") or "").strip().lower()
    if bar and bar not in BARS:
        raise ConfigError(f"SCOOT_BAR must be one of {', '.join(BARS)}, got {bar!r}")
    return detect({"SCOOT_TERMINAL": forced, "SCOOT_BAR": bar,
                   "TERMINAL_EMULATOR": get("TERMINAL_EMULATOR") or "", "TERM_PROGRAM": get("TERM_PROGRAM") or "",
                   "TMUX": get("TMUX") or ""})


def _as_bool(value: str) -> bool:
    return value.strip().lower() not in ("false", "0", "no", "off", "")


DEFAULT_MODEL_ALIAS = "default"  # the default provider's preferred model (gpt-6.2-sol on OpenAI)
AUTO_MODEL_ALIAS = "auto"        # opt-in: pick a model per turn from the live list (routing seed)


def is_model_alias(model: Optional[str]) -> bool:
    return (model or "").strip().lower() in (DEFAULT_MODEL_ALIAS, AUTO_MODEL_ALIAS, "")


MODEL_SOURCES = ("flag", "env", "folder", "everywhere", "default")


def _resolve_model_setting(model_env: Optional[str], root=None) -> Tuple[str, str]:
    """``(model, source)`` below the CLI flag (applied later): SCOOT_MODEL → the model saved for
    ``root`` → the model saved for every folder → default."""
    if model_env:
        return model_env, "env"
    try:
        from .preferences import get_model, model_source

        saved = get_model(root)
        if saved:
            return saved, model_source(root) or "everywhere"
    except Exception:
        pass
    return DEFAULT_MODEL_ALIAS, "default"


def _compact_at(raw: Optional[str]) -> int:
    """``SCOOT_COMPACT_AT``: a token count from 1,000 up, or unset / ``0`` / ``auto`` to follow the
    model's window."""
    text = (raw or "").strip().lower()
    if text in ("", "0", "auto"):
        return 0
    try:
        value = int(text)
    except ValueError:
        raise ConfigError(f"SCOOT_COMPACT_AT must be an integer or 'auto', got {raw!r}")
    if not (1_000 <= value <= 100_000_000):
        raise ConfigError(f"SCOOT_COMPACT_AT must be between 1000 and 100000000, got {value}")
    return value


EFFORTS = ("low", "medium", "high", "xhigh")
_EFFORT_OFF = ("off", "none", "0", "false", "no")


def normalize_effort(value: str) -> Optional[str]:
    """``low|medium|high|xhigh`` as given, ``""`` for off, ``None`` for anything else."""
    v = (value or "").strip().lower()
    if v in _EFFORT_OFF:
        return ""
    return v if v in EFFORTS else None


def _resolve_effort_setting(effort_env: Optional[str]) -> Tuple[str, str]:
    """``(effort, source)`` below the ``--effort`` flag: SCOOT_EFFORT → the saved ``/effort`` choice →
    medium. ``""`` means no effort is sent."""
    if effort_env is not None and effort_env.strip() != "":
        v = effort_env.strip().lower()
        return ("" if v in _EFFORT_OFF else v), "env"
    try:
        from .preferences import get_effort

        saved = get_effort()
        if saved is not None:
            return saved, "saved"
    except Exception:
        pass
    return "medium", "default"


def _resolve_logo_setting(logo_env: Optional[str]) -> bool:
    """Mascot on/off precedence (below the --no-logo flag): SCOOT_LOGO env → saved pref → on."""
    if logo_env is not None and logo_env.strip() != "":
        return _as_bool(logo_env)
    try:
        from .preferences import get_logo

        saved = get_logo()
        return True if saved is None else saved
    except Exception:
        return True


@dataclass(frozen=True)
class Config:
    """Resolved runtime configuration."""

    proxy: str = DEFAULT_PROXY
    provider: str = ""  # default provider name; empty → first provider with a key, else ollama
    model: str = DEFAULT_MODEL_ALIAS  # "default" | "auto" | a model id, ideally provider/model
    model_source: str = "default"  # where ``model`` came from: flag | env | folder | everywhere | default
    effort: str = "medium"  # reasoning effort for models that take it: low | medium | high | xhigh | "" (off)
    effort_source: str = "default"  # where ``effort`` came from: flag | env | saved | default
    branch_refresh: int = 10  # seconds between idle checks of the Git branch at the prompt; 0 = never
    timeout: int = 120
    max_steps: int = 100
    compact_at: int = 0  # tokens of context that trigger compaction; 0 follows the model's window
    approval: str = "yolo"
    root: Path = Path.cwd()
    verbose: bool = False
    stream: bool = True  # stream tokens live (SSE) when the UI/terminal supports it
    panel: bool = True  # show the persistent bottom status bar in the REPL (TTY only)
    dock: bool = True  # pin the prompt to a fixed bottom row; output scrolls above it (TTY only)
    terminal: str = "default"  # the detected terminal profile (termcaps.py); SCOOT_TERMINAL overrides
    terminal_label: str = "terminal"  # that terminal's name, for /status
    bar: str = "region"  # status bar: region (pinned, with the dock) | inline (a line above each prompt)
    resume: str = "auto"  # launch resume policy: hint (show last) | auto (reload last) | off
    workspace_context: bool = True  # inject a compact repo map (git + tree) into the agent prompt
    hidden_files: bool = True  # search and the repo map see dot-paths (.github/); the path policy still applies
    labels: bool = True  # show role labels/gutters (❯ you / ⏺ scoot) in the REPL transcript
    verbosity: str = "full"  # feed detail: full (tool log) | compact (transient tool line) | quiet (no reasoning)
    images: bool = True  # detect dropped image paths + describe them with a vision model (M22)
    vision_model: str = "auto"  # provider/model for image descriptions, or "auto" → pick a capable one
    image_max_bytes: int = 4 * 1024 * 1024  # per-image cap (no downscale without a 3rd-party lib)
    editor: str = "idea"  # external editor for the open_editor tool: idea | vscode
    scope: str = "workspace"  # where file tools may go: workspace (ask once outside it) | anywhere
    env_files: Tuple[str, ...] = ()  # the .env files that were read, in load order (shown by /status)
    ignored_project_keys: Tuple[str, ...] = ()  # keys the project .env tried to set that only the user may set
    logo: bool = True  # mascot in the launch banner + status-bar face (--no-logo / SCOOT_LOGO / /logo)
    emoji: bool = True  # 🛴 transcript label; off → ⏺ for terminals without an emoji font (--no-emoji)

    # ── Loading ────────────────────────────────────────────────────────────────
    @classmethod
    def load(cls, cwd: Optional[Path] = None) -> "Config":
        """Load config from the ``.env`` files + environment variables, falling back to defaults."""
        cwd = (cwd or Path.cwd()).resolve()
        files = env_files(cwd)
        project = find_project_env(cwd)
        ignored: List[str] = []
        for env_file in files:
            if env_file == project:
                load_dotenv(env_file, allow=project_env_key_allowed)
                ignored = rejected_project_keys(env_file)
            else:
                load_dotenv(env_file)

        get = os.environ.get

        def _int(key: str, default: int, low: int, high: int) -> int:
            raw = get(key)
            if raw is None or raw.strip() == "":
                return default
            try:
                value = int(raw.strip())
            except ValueError:
                raise ConfigError(f"{key} must be an integer, got {raw!r}")
            if not (low <= value <= high):
                raise ConfigError(f"{key} must be between {low} and {high}, got {value}")
            return value

        root = Path(get("SCOOT_ROOT", str(cwd))).resolve()
        model, model_source = _resolve_model_setting(get("SCOOT_MODEL"), root)
        profile = _terminal_profile(get)
        effort, effort_source = _resolve_effort_setting(get("SCOOT_EFFORT"))
        return cls(
            proxy=get("HTTPS_PROXY") or get("https_proxy") or DEFAULT_PROXY,
            env_files=tuple(str(f) for f in files),
            ignored_project_keys=tuple(ignored),
            provider=get("SCOOT_PROVIDER", "").strip().lower(),
            model=model,
            model_source=model_source,
            effort=effort,
            effort_source=effort_source,
            branch_refresh=_int("SCOOT_BRANCH_REFRESH", 10, 0, 3600),
            timeout=_int("SCOOT_TIMEOUT", 120, 1, 86_400),
            max_steps=_int("SCOOT_MAX_STEPS", 100, 1, 10_000),
            compact_at=_compact_at(get("SCOOT_COMPACT_AT")),
            approval=get("SCOOT_APPROVAL", "yolo"),
            root=root,
            verbose=_as_bool(get("SCOOT_VERBOSE", "false")),
            stream=_as_bool(get("SCOOT_STREAM", "true")),
            panel=_as_bool(get("SCOOT_PANEL", "true")),
            dock=_as_bool(get("SCOOT_DOCK", "true")),
            terminal=profile.name,
            terminal_label=profile.label,
            bar=profile.bar,
            resume=get("SCOOT_RESUME", "auto").strip().lower(),
            workspace_context=_as_bool(get("SCOOT_WORKSPACE_CONTEXT", "true")),
            hidden_files=_as_bool(get("SCOOT_HIDDEN_FILES", "true")),
            labels=_as_bool(get("SCOOT_LABELS", "true")),
            verbosity=get("SCOOT_VERBOSITY", "full").strip().lower(),
            images=_as_bool(get("SCOOT_IMAGES", "true")),
            vision_model=get("SCOOT_VISION_MODEL", "auto"),
            image_max_bytes=_int("SCOOT_IMAGE_MAX_BYTES", 4 * 1024 * 1024, 1024, 512 * 1024 * 1024),
            editor=get("SCOOT_EDITOR", "idea").strip().lower(),
            scope=get("SCOOT_SCOPE", "workspace").strip().lower(),
            logo=_resolve_logo_setting(get("SCOOT_LOGO")),
            emoji=_as_bool(get("SCOOT_EMOJI", "true")),
        )

    def override(self, **kwargs) -> "Config":
        """Return a copy with the given (non-None) fields overridden: the CLI-flag layer.

        A ``model`` here is the flag. A new ``root`` (``--root``) without one re-resolves the saved
        model for that folder, unless the flag or ``SCOOT_MODEL`` already decided it.
        """
        clean = {k: v for k, v in kwargs.items() if v is not None}
        if "root" in clean:
            clean["root"] = Path(clean["root"]).resolve()
        if "effort" in clean:
            clean.setdefault("effort_source", "flag")
            if str(clean["effort"]).strip().lower() in _EFFORT_OFF:
                clean["effort"] = ""
        if "model" in clean:
            clean.setdefault("model_source", "flag")
        elif "root" in clean and self.model_source not in ("flag", "env") and clean["root"] != self.root:
            clean["model"], clean["model_source"] = _resolve_model_setting(None, clean["root"])
        return replace(self, **clean)

    def resolve_model(self, task_hint: str = "") -> str:
        """The qualified ``provider/model`` for the configured preference.

        ``default`` is the default provider's preferred model (``gpt-6.2-sol`` on OpenAI). ``auto`` is
        the per-turn heuristic over the live model list; before that list exists it resolves the same
        way as ``default``.
        """
        from .providers.base import qualify
        from .providers.registry import default_provider_name, fallback_model

        if is_model_alias(self.model):
            return fallback_model(self)
        return qualify(default_provider_name(self), self.model)

