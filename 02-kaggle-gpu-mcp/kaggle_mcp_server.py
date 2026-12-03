#!/usr/bin/env python3
"""Kaggle GPU & Dataset Orchestration MCP Server (tofu-labs)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from mcp.server.mcpserver import MCPServer

DEFAULT_TIMEOUT_S = int(os.getenv("TOFU_KAGGLE_TIMEOUT_S", "120"))

mcp = MCPServer(
    name="kaggle-gpu",
    description="Kaggle MCP Server for pushing GPU notebooks, monitoring runs, downloading checkpoints, and managing datasets.",
)


def run_kaggle_cli(args: list[str], timeout_s: int = DEFAULT_TIMEOUT_S) -> str:
    cmd = [sys.executable, "-m", "kaggle"] + args
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(10, int(timeout_s)),
        )
        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip()
            return f"Error (code {proc.returncode}):\n{err}"
        return proc.stdout.strip() or "Success (no output)."
    except subprocess.TimeoutExpired:
        return f"Error: Kaggle CLI command timed out after {timeout_s}s: {' '.join(args)}"
    except Exception as exc:
        return f"Exception executing command {args}: {exc}"


@mcp.tool()
def kaggle_kernels_push(kernel_dir: str) -> str:
    """Push a local notebook/kernel folder containing kernel-metadata.json to Kaggle to start execution on GPU."""
    return run_kaggle_cli(["kernels", "push", "-p", str(Path(kernel_dir).resolve())])


@mcp.tool()
def kaggle_kernels_status(kernel_slug: str) -> str:
    """Check the running status of a Kaggle kernel/notebook (e.g., 'username/my-kernel-slug')."""
    return run_kaggle_cli(["kernels", "status", kernel_slug])


@mcp.tool()
def kaggle_kernels_output(kernel_slug: str, output_path: str) -> str:
    """Download output artifacts, logs, or model checkpoints from a finished Kaggle kernel to a local folder."""
    out_dir = Path(output_path).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    return run_kaggle_cli(["kernels", "output", kernel_slug, "-p", str(out_dir)])


@mcp.tool()
def kaggle_kernels_list(search: str = "", mine: bool = True) -> str:
    """List Kaggle kernels. If mine=True, lists your own kernels; otherwise searches public kernels."""
    args = ["kernels", "list"]
    if mine:
        args.append("--mine")
    if search:
        args.extend(["-s", search])
    return run_kaggle_cli(args)


@mcp.tool()
def kaggle_datasets_list(search: str = "") -> str:
    """Search or list datasets available on Kaggle."""
    args = ["datasets", "list"]
    if search:
        args.extend(["-s", search])
    return run_kaggle_cli(args)


@mcp.tool()
def kaggle_datasets_download(dataset_slug: str, output_path: str, unzip: bool = True) -> str:
    """Download a dataset from Kaggle to a local directory."""
    out_dir = Path(output_path).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    args = ["datasets", "download", dataset_slug, "-p", str(out_dir)]
    if unzip:
        args.append("--unzip")
    return run_kaggle_cli(args)


@mcp.tool()
def kaggle_models_list(search: str = "") -> str:
    """Search or list models on Kaggle."""
    args = ["models", "list"]
    if search:
        args.extend(["-s", search])
    return run_kaggle_cli(args)


if __name__ == "__main__":
    mcp.run("stdio")
