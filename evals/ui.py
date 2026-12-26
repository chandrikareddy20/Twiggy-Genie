from stack import stack, ROOT
import subprocess

with stack(interval=4):
    subprocess.run(["node", "evals/ui.mjs"], cwd=ROOT, check=True, timeout=150)
