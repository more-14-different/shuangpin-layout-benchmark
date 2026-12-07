"""Reuse the frozen moving-hand and four-code collision replay for the QR layout."""
from pathlib import Path
import qaz7_er_extras as replay

replay.WORK = Path(__file__).resolve().parents[1] / "research/.cache/wsx4-nv-qr-r11"

if __name__ == "__main__":
    replay.main()
