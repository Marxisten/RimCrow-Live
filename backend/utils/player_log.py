"""Player.log prefixes shared by the log viewer, diagnostic summaries and evidence scan."""
import re

PLAYER_HEADER = re.compile(
    r"^(?P<timestamp>\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?)(?:Z|[+-]\d\d:\d\d)?\s+"
    r"(?P<level>TRACE|DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL|FATAL|ASSERT|EXCEPTION)\s+"
    r"(?:\[(?:Verse|RimWorld|Game|Main|UnityDebug|Waylith|RimWorldWaylith)\]\s*)?"
)
PLAYER_LEVELS = {
    "TRACE": "DEBUG", "WARN": "WARNING", "CRITICAL": "ERROR", "FATAL": "ERROR", "ASSERT": "ERROR", "EXCEPTION": "ERROR",
}


# Only peel runtime wrappers in actual stack frames, never in log messages or patch registrations.
_FRAME = re.compile(r'^(?:at\s+)?(?:\((?:wrapper |dynamic method)[^)]*\)\s+)?'
                    r'([\w.$+`<>/:]+)\s*\(')
_WRAPPER = re.compile(r'^(?:MonoMod\.Utils\.DynamicMethodDefinition[.:]|'
                      r'(?:System\.Reflection\.)?(?:InvokeStub_|InvokeMessageMethod_))')
_NOISE = ('System.', 'UnityEngine.', 'Verse.Log.', 'Mono.', 'MonoMod.', 'Waylith.',
          'RimWorldWaylith.', 'HarmonyLib.', 'mscorlib.', 'Microsoft.')


def frame_target(line):
    match = _FRAME.match(line.strip()[:1500])
    if not match:
        return ''
    symbol = match[1].lstrip(".")
    target = _WRAPPER.sub('', symbol)
    if target != symbol:
        target = re.sub(r'_Patch\d+$', '', target)
    target = target.replace(':', '.').strip('.')
    return target if '.' in target and not target.startswith(_NOISE) else ''


def useful_frames(text):
    for line in text.splitlines():
        if target := frame_target(line):
            yield target
