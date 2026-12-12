import sys
from pathlib import Path

# Make `import storage` work in tests (streamlit run adds the app folder to sys.path itself).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
