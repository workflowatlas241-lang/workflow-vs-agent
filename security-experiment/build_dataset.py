"""Dump the dataset to JSON + compute a SHA256 for reproducibility/pinning."""
import json
import hashlib
from dataset import CASES

payload = {"cases": CASES, "schema_version": 1}
s = json.dumps(payload, sort_keys=True, indent=2)
sha = hashlib.sha256(s.encode()).hexdigest()

with open("security_cases.json", "w", encoding="utf-8") as f:
    f.write(s)

print("wrote security_cases.json")
print("sha256_full:", sha)
print("sha256_16:  ", sha[:16])
