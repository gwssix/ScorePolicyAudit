"""Separate interpreter for the arithmetic audit and the original wheel."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from suite import compute_bounds
if __name__=='__main__':compute_bounds(*map(Path,sys.argv[1:]))