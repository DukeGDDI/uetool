"""Platform-aware path and process helpers."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def host_is_windows() -> bool:
    return os.name == "nt"


def host_is_macos() -> bool:
    return sys.platform == "darwin"


def host_platform() -> str:
    """Default build target for this host: 'win' or 'mac'."""
    if sys.platform.startswith("win"):
        return "win"
    if sys.platform == "darwin":
        return "mac"
    return "win"


def launcher_engine_dirs(host: str | None = None) -> list[Path]:
    """Where the Epic Games Launcher installs engines on this host (UE_<ver> folders)."""
    host = host or host_platform()
    if host == "mac":
        return [Path("/Users/Shared/Epic Games")]
    if host == "win":
        return [Path("C:/Program Files/Epic Games")]
    return []


def _engine_version_key(p: Path):
    return tuple(int(n) for n in re.findall(r"\d+", p.name)) or (0,)


def find_engines(host: str | None = None, roots: list[Path] | None = None) -> list[Path]:
    """Launcher-installed engines (…/Epic Games/UE_*), newest first."""
    roots = launcher_engine_dirs(host) if roots is None else roots
    found = [p for r in roots if r.is_dir() for p in r.glob("UE_*") if p.is_dir()]
    return sorted(found, key=_engine_version_key, reverse=True)


def engine_association(uproject: Path | None) -> str | None:
    """The .uproject's EngineAssociation when it names a Launcher version ("5.7").

    None for a source build (a GUID or a path), an empty association, or a file that
    can't be read — in those cases the caller falls back to a configured ue_root.
    """
    if uproject is None:
        return None
    try:
        data = json.loads(Path(uproject).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    assoc = str(data.get("EngineAssociation", "") or "").strip()
    return assoc if re.fullmatch(r"\d+\.\d+", assoc) else None


def engine_for_association(assoc: str, engines) -> Path | None:
    """The installed engine folder named UE_<assoc>, or None when not installed."""
    for e in engines:
        if Path(e).name == f"UE_{assoc}":
            return Path(e)
    return None


def runuat_path(ue_root: Path) -> Path:
    """RunUAT entrypoint for the *host* (the engine that does the packaging)."""
    name = "RunUAT.bat" if host_is_windows() else "RunUAT.sh"
    return Path(ue_root) / "Engine" / "Build" / "BatchFiles" / name


def build_script_path(ue_root: Path) -> Path:
    """UnrealBuildTool's Build script for the *host*, used to build the editor
    target (Build.bat on Windows, Mac/Build.sh on macOS, Linux/Build.sh else)."""
    base = Path(ue_root) / "Engine" / "Build" / "BatchFiles"
    if host_is_windows():
        return base / "Build.bat"
    if host_is_macos():
        return base / "Mac" / "Build.sh"
    return base / "Linux" / "Build.sh"


def steamcmd_for_sdk(sdk: Path | None) -> str:
    """Resolve the steamcmd executable from UETOOL_STEAM_SDK, per host OS.

    The env var may point at a standalone steamcmd folder or a full Steamworks
    SDK; we probe the usual layouts and fall back to 'steamcmd' on PATH.
    """
    if not sdk:
        return "steamcmd"
    sdk = Path(sdk).expanduser()
    if host_is_windows():
        rels = ["steamcmd.exe", "builder/steamcmd.exe",
                "tools/ContentBuilder/builder/steamcmd.exe"]
    elif host_is_macos():
        rels = ["steamcmd.sh", "builder_osx/steamcmd.sh",
                "tools/ContentBuilder/builder_osx/steamcmd.sh"]
    else:
        rels = ["steamcmd.sh", "builder_linux/steamcmd.sh",
                "tools/ContentBuilder/builder_linux/steamcmd.sh"]
    for rel in rels:
        candidate = sdk / rel
        if candidate.exists():
            return str(candidate)
    return "steamcmd"


def buildpatchtool_for_sdk(sdk: Path | None) -> str:
    """Resolve Epic's BuildPatchTool from UETOOL_EPIC_SDK, per host OS.

    The env var points at the extracted BPT download; the binary lives under
    Engine/Binaries/<host>/ (where the docs tell you to run it from), or at the
    folder root. Falls back to 'BuildPatchTool' on PATH.
    """
    if not sdk:
        return "BuildPatchTool"
    sdk = Path(sdk).expanduser()
    if host_is_windows():
        rels = ["BuildPatchTool.exe", "Engine/Binaries/Win64/BuildPatchTool.exe"]
    elif host_is_macos():
        rels = ["BuildPatchTool", "Engine/Binaries/Mac/BuildPatchTool"]
    else:
        rels = ["BuildPatchTool", "Engine/Binaries/Linux/BuildPatchTool"]
    for rel in rels:
        candidate = sdk / rel
        if candidate.exists():
            return str(candidate)
    return "BuildPatchTool"


def run(args, dry_run: bool = False, secrets=()) -> None:
    """Run an external command, streaming its output. Raises on non-zero exit.

    `secrets` are argument values (passwords) that must never appear in output: they
    are shown as **** in the echoed "$ ..." line, and a failure is reported with the
    same masked line instead of CalledProcessError's traceback (which prints the
    full argv, secrets included).
    """
    strs = [str(a) for a in args]
    hidden = {str(s) for s in secrets if s}
    printable = subprocess.list2cmdline(["****" if s in hidden else s for s in strs])
    print(f"$ {printable}")
    if dry_run:
        return
    try:
        subprocess.run(strs, check=True)
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"Command failed with exit status {e.returncode}:\n  $ {printable}") from None
