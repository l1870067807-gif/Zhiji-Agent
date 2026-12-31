"""Entry point for the desktop shortcut."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent))

if __name__=="__main__":
    (ROOT.parent/"知识库").mkdir(exist_ok=True)
    from zhiji.console_ui import main
    main()
