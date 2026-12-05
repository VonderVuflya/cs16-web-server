"""Check the allocation ownership of the pinned Xash Go transport."""

import re
import sys
from pathlib import Path


source = Path(sys.argv[1]).read_text()
declaration = "static int NET_SendLong("
send_long = source.split(declaration, 1)[1].split("\n}\n", 1)[0]
cleanup = send_long.split("\ncleanup:\n", 1)[1]
released = re.findall(r"\bfree\(([^()]*)\)", cleanup)
owners = ["fragment_data_block", "fragments", "sizes"]

if sorted(released) != sorted(owners):
    sys.exit(f"NET_SendLong must release each allocation once, got: {released}")
if re.search(r"\bfragments\s*\[", cleanup):
    sys.exit("NET_SendLong cleanup must not read fragment views")

if len(sys.argv) == 3:
    Path(sys.argv[2]).write_text(f"{declaration}{send_long}\n}}\n")
