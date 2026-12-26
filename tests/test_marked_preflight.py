"""Check the terminal message on a preflight failure before any scratch work."""
from pathlib import Path
import subprocess
import sys


def test_cli_missing_parent(tmp_path):
    out = tmp_path / "missing" / "report.csv"
    result = subprocess.run(
        [sys.executable, "-B", "-m", "marked139.demo", str(tmp_path / "no-mesh"),
         str(out), "--pairs", str(tmp_path / "no-pairs"), "--owner", "test",
         "--channel", "mark", "--mark-sha256", "0" * 64],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, timeout=25,
    )
    assert result.returncode
    assert result.stderr.strip()
    assert "Traceback" not in result.stderr
    assert not list(tmp_path.iterdir())
