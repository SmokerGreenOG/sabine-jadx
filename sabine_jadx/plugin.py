"""
Sabine Jadx Plugin — APK to Java decompiler.
Implements the SabineToolPlugin protocol.
Signed: SmokerGreenOG
"""
import subprocess
import os
import shutil
from pathlib import Path
from typing import Optional

from sabine_tool_api import (
    ToolMetadata, ToolRequest, ToolResult, ToolStatus,
    ExternalDependency, InstallationMode, SabineToolPlugin,
)

_JAVA_DEP = ExternalDependency(
    dependency_id="java",
    display_name="Java Runtime 17+",
    executable_names=("java", "java.exe"),
    supported_versions=">=17",
    installation_mode=InstallationMode.MANUAL_ONLY,
    official_sources=("https://adoptium.net",),
)

_JADX_DEP = ExternalDependency(
    dependency_id="jadx",
    display_name="Jadx Decompiler",
    executable_names=("jadx", "jadx.bat"),
    environment_variables=("JADX_HOME",),
    supported_versions="1.5.5",
    installation_mode=InstallationMode.MANAGED_BINARY,
    official_sources=("https://github.com/skylot/jadx/releases",),
)

METADATA = ToolMetadata(
    tool_id="jadx",
    display_name="Jadx APK Decompiler",
    plugin_version="1.0.0",
    operations=("decompile", "version"),
    supported_platforms=("windows", "linux", "macos"),
    requires_network=False,
    executes_external_code=True,
    dependencies=(_JAVA_DEP, _JADX_DEP),
)

_TOOL_DIR = Path.home() / ".sabine" / "tools" / "jadx"
_JADX_JAR = _TOOL_DIR / "lib" / "jadx-1.5.5-all.jar"


def _find_java() -> str | None:
    return shutil.which("java") or shutil.which("java.exe")


def _find_jadx() -> str | None:
    # 1. Environment
    if p := os.environ.get("JADX_HOME"):
        return str(Path(p) / "bin" / "jadx")
    # 2. PATH
    for name in ("jadx", "jadx.bat"):
        if exe := shutil.which(name):
            return exe
    # 3. Managed
    if _JADX_JAR.exists() and _find_java():
        return str(_JADX_JAR)  # caller must use java -jar
    return None


def probe() -> ToolStatus:
    java = _find_java()
    if not java:
        return ToolStatus(
            dependency_id="java",
            available=False,
            reason="Java 17+ not found on PATH. Install from https://adoptium.net",
        )
    
    jadx = _find_jadx()
    if not jadx:
        return ToolStatus(
            dependency_id="jadx",
            available=False,
            reason="Jadx not found. Set JADX_HOME or install via Sabine Core.",
        )
    
    return ToolStatus(
        dependency_id="jadx",
        available=True,
        path=Path(jadx),
        version=None,  # lazy, probe on demand
        supported=True,
    )


def execute(request: ToolRequest) -> ToolResult:
    if request.operation == "decompile":
        return _decompile(request)
    elif request.operation == "version":
        return _get_version()
    return ToolResult(
        success=False, tool_id="jadx", operation=request.operation,
        error_code="UNKNOWN_OPERATION",
        error_message=f"Unknown operation: {request.operation}",
    )


def _decompile(request: ToolRequest) -> ToolResult:
    status = probe()
    if not status.available:
        return ToolResult.requires_dependency("jadx", status.dependency_id)
    
    apk = request.arguments.get("apk_path", "")
    output = request.arguments.get("output_dir", "jadx_output")
    
    if not apk or not Path(apk).exists():
        return ToolResult(success=False, tool_id="jadx", operation="decompile",
                          error_code="INVALID_INPUT", error_message=f"APK not found: {apk}")
    
    jadx = _find_jadx()
    java = _find_java()
    
    # If we found a JAR, use java -jar; otherwise use the CLI wrapper
    if jadx and jadx.endswith(".jar"):
        cmd = [java, "-jar", jadx, "-d", output, apk]
    elif jadx:
        cmd = [jadx, "-d", output, apk]
    else:
        return ToolResult(success=False, tool_id="jadx", operation="decompile",
                          error_code="TOOL_UNAVAILABLE")
    
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    errors = (r.stdout + r.stderr).count("ERROR")
    
    return ToolResult(
        success=r.returncode == 0,
        tool_id="jadx",
        operation="decompile",
        data={"output_dir": output, "errors": errors},
        stdout=r.stdout[-2000:],
        stderr=r.stderr[-1000:],
        return_code=r.returncode,
    )


def _get_version() -> ToolResult:
    status = probe()
    if not status.available:
        return ToolResult(success=False, tool_id="jadx", operation="version",
                          error_code="TOOL_UNAVAILABLE")
    
    jadx = _find_jadx()
    java = _find_java()
    
    if jadx and jadx.endswith(".jar"):
        cmd = [java, "-jar", jadx, "--version"]
    elif jadx:
        cmd = [jadx, "--version"]
    else:
        return ToolResult(success=False, tool_id="jadx", operation="version")
    
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    return ToolResult(
        success=True, tool_id="jadx", operation="version",
        data={"version": r.stdout.strip()},
        stdout=r.stdout.strip(),
    )


def cancel(request_id: str) -> bool:
    return False  # jadx doesn't support cancellation mid-decompile (JVM)


def cleanup() -> None:
    pass


# ─── Legacy convenience API (keeps backward compat) ───

def decompile(apk_path: str, output_dir: Optional[str] = None) -> dict:
    """Legacy convenience wrapper. Prefer execute() for new code."""
    req = ToolRequest(operation="decompile", arguments={
        "apk_path": apk_path,
        "output_dir": output_dir or "jadx_output",
    })
    result = execute(req)
    return {
        "success": result.success,
        "output_dir": result.data.get("output_dir", ""),
        "errors": result.data.get("errors", 0),
    } if result.success else {"success": False, "error": result.error_message}


def version() -> str:
    """Legacy convenience wrapper."""
    result = _get_version()
    return result.data.get("version", "1.5.5")


# ─── SabineToolPlugin class (factory-based entry point) ───

class JadxPlugin(SabineToolPlugin):
    """Jadx APK Decompiler plugin implementing SabineToolPlugin protocol."""

    metadata = METADATA

    def probe(self) -> ToolStatus:
        return probe()

    def execute(self, request: ToolRequest) -> ToolResult:
        return execute(request)

    def cancel(self, request_id: str) -> bool:
        return cancel(request_id)

    def cleanup(self) -> None:
        cleanup()


def create_plugin() -> JadxPlugin:
    """Factory function for sabine_core.tools entry point."""
    return JadxPlugin()
