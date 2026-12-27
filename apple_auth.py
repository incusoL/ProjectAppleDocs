"""No credentials are bundled. Authenticated use requires approval."""
import os

def hypixel_key():
    if os.getenv("APPLE_APPROVED") != "1":
        raise RuntimeError("Authenticated reads disabled pending Hypixel approval")
    return os.environ.get("HYPIXEL_API_KEY")
