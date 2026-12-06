"""Dump the dataset to JSON + compute a SHA256 for reproducibility/pinning."""
import json
import hashlib
from dataset import CASES

payload = {"cases": CASES, "schema_version": 1}
s = json.dumps(payload, sort_keys=True, indent=2)
data = s.encode("utf-8")
sha = hashlib.sha256(data).hexdigest()

with open("security_cases.json", "wb") as f:
    f.write(data)

print("wrote security_cases.json")
print("sha256_full:", sha)
print("sha256_16:  ", sha[:16])
