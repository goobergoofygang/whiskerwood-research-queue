"""Stamp one version number into every place a Whiskerwood mod shows it.

    python3 set_mod_version.py <mod> <version> <file> [<file> ...]
    e.g. python3 set_mod_version.py auto-assign 1.2 BP_MapLoad.txt BP_MainMenuLoad.txt AutoAssign.uplugin

Files are edited in place. Per mod it sets:
  - the Mod Options heading (the first option's optionDisplayName), e.g. "Auto-Assign Whiskers v1.2"
    (Research Queue has no Mod Options; its panel title "Research queue" gets the version instead)
  - the modlog "ready" line, e.g. "[AutoAssign] v1.2 ready"
  - "Version" in the .uplugin
Running it again with the same number changes nothing, so it is safe to re-run on every build.
Mike's rule: keep one number for all test builds; only change it when publishing.
"""
import re, sys

V = r'(?: v\d+(?:\.\d+)*)?'  # an existing " vX.Y" suffix, if any

MODS = {
    'auto-assign': [
        (r'(PinName="optionDisplayName"[^\n]*?DefaultValue="Auto-Assign Whiskers)' + V + '"', r'\g<1> v{v}"'),
        (r'\[AutoAssign\] v\d+(?:\.\d+)* ready', '[AutoAssign] v{v} ready'),
    ],
    'build-queue': [
        (r'(PinName="optionDisplayName"[^\n]*?DefaultValue="Build Queue)' + V + '"', r'\g<1> v{v}"'),
        (r'\[BuildQueue\] v\d+(?:\.\d+)* ready', '[BuildQueue] v{v} ready'),
    ],
    'research-queue': [
        # panel title, both the normal and the empty-queue text (blueprint and generator source)
        (r'(DefaultValue=")Research queue' + V + '(: empty)?"', r'\g<1>Research queue v{v}\g<2>"'),
        (r"'Research queue" + V + "(: empty)?'", r"'Research queue v{v}\g<1>'"),
        (r'\[ResearchQueue\](?: v\d+(?:\.\d+)*)? ready, queue=', '[ResearchQueue] v{v} ready, queue='),
    ],
}
UPLUGIN = (r'("Version"\s*:\s*")[^"]*(")', r'\g<1>{v}\g<2>')


def main():
    if len(sys.argv) < 4 or sys.argv[1] not in MODS:
        sys.exit(__doc__)
    mod, ver, files = sys.argv[1], sys.argv[2].lstrip('v'), sys.argv[3:]
    if not re.fullmatch(r'\d+(\.\d+)*', ver):
        sys.exit('version must look like 1.2')
    for f in files:
        text = open(f, encoding='utf-8', newline='').read()
        rules = [UPLUGIN] if f.endswith('.uplugin') else MODS[mod]
        total = 0
        for pat, rep in rules:
            text, n = re.subn(pat, rep.replace('{v}', ver), text)
            total += n
        open(f, 'w', encoding='utf-8', newline='').write(text)
        print(f'{f}: {total} place(s) set to v{ver}')
        if total == 0:
            print('  WARNING: nothing matched; check the file is this mod\'s source')


if __name__ == '__main__':
    main()
