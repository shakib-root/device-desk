import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devdriver.loop import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
