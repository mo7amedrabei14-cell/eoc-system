"""One-off maintenance script: drop voice-only copy keys from the studio content."""
import re

PATH = "frontend/src/intelligence/studio/content.js"
KEYS = (
    "mic",
    "micStop",
    "recording",
    "transcribing",
    "reviewVoice",
    "consent",
    "consentNeeded",
    "insertVoice",
    "voiceUnavailable",
    "voiceFailed",
    "emptyRecording",
    "noFemaleVoice",
    "discard",
    "transcribeRetry",
    "transcribeFailed",
    "transcribePartial",
    "voicePermissionDenied",
    "voiceNoMicrophone",
    "voiceDeviceBusy",
    "voiceInsecure",
    "voiceTooShort",
    "voiceEmpty",
    "voiceReviewHint",
)

pattern = re.compile(r"^\s*(" + "|".join(KEYS) + r")\s*:")

with open(PATH, encoding="utf-8") as handle:
    lines = handle.readlines()

kept = [line for line in lines if not pattern.match(line)]
with open(PATH, "w", encoding="utf-8") as handle:
    handle.writelines(kept)

print("removed", len(lines) - len(kept), "voice copy lines")
