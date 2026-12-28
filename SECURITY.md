# Security

This is offline research software. It opens no network port and processes local files.

- **Untrusted data.** MAT and ZIP files are read with SciPy and the standard library, and nothing is extracted to disk. Shapes, gaps and values are checked. Only read files from a source you trust, and compare the checksums in `configs/data_manifest.json`.
- **Network.** Only `scripts/download_data.py` uses the network. It reads two public archives and checks SHA-256.
- **Dependencies.** `requirements-lock.txt` pins versions with hashes. CI runs `pip-audit` on it. GitHub Actions are pinned to commits.
- **Accepted finding (22 December 2026).** CVE-2026-137940 in Pillow (a dependency of Matplotlib): a crafted image can crash `ImageMath` division.
  The fix is merged and planned for Pillow 13.1.0 (2 January 2027), which was not released on 28 December 2026. This project does not use `ImageMath`, which CI checks, and does not open images. The audit ignores only this entry. Remove the exception once a fix is out.
- **Confidential data.** The project holds no team, employer or personal data.
- **Safety.** The code must not control or protect a real battery. It was tested on recorded files only. It has no protection functions, and its stated uncertainty can be too small, see [EVALUATION.md](docs/EVALUATION.md).

Please report a problem through GitHub's private vulnerability reporting for this repository, or open an issue if it is not sensitive.
