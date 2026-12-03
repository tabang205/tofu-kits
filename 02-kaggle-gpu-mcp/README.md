# 02-kaggle-gpu-mcp

An MCP `stdio` wrapper over the official `kaggle` Python CLI. It lets your editor push a local notebook folder to Kaggle's free T4/P100 GPUs, check job status, and pull trained weights back down without touching the web UI.

## Exposed tools

- `kaggle_kernels_push(kernel_dir)`: pushes a directory containing `kernel-metadata.json`.
- `kaggle_kernels_status(kernel_slug)`: polls current run status.
- `kaggle_kernels_output(kernel_slug, output_path)`: downloads logs, metrics JSONs, and model checkpoints.
- `kaggle_kernels_list(search, mine)`: lists your kernels or searches public ones.
- `kaggle_datasets_list` / `kaggle_datasets_download`: searches and downloads datasets with automatic unzip.
- `kaggle_models_list(search)`: searches public Kaggle Models.

## Setup

```bash
pip install -r requirements.txt
```

Provide `KAGGLE_USERNAME` and `KAGGLE_KEY` in `mcp_config.example.json` (or place `~/.kaggle/kaggle.json` on disk). Subprocess calls default to a 120s timeout; override it with `TOFU_KAGGLE_TIMEOUT_S`.
