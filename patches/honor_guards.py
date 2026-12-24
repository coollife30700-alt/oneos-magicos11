#!/usr/bin/env python3
"""Guard Honor MagicOS 11's services-magic.jar against One UI's host daemons and HALs.

Applied to /system/framework/services-magic.jar decoded with apktool:
  1. IOemNetd$Stub$Proxy: every method that transacts throws RemoteException at entry
     so Honor's custom netd transaction codes never hit One UI's Samsung netd.
  2. sys.powerctl -> oneos.guest.powerctl in MemRebootStatus and HnBehaviorCollectManager.
  3. ctl.start -> oneos.guest.ctl.start in HwGeneralService, HwStorageManagerServiceEx$1$1,
     HwAudioServiceEx, and HwShutdownThreadImpl so Honor never triggers One UI's init.
  4. HwSyntheticPasswordManager: weaverLinkToDeath and weaverPrepareWork return at entry
     so Honor never pokes hardware weaver.
  5. SwapSpace (HyperHold): initHyperholdSpace returns at entry and connectVold returns
     false so Honor's swap/memory extension never touches host vold.

Usage: honor_guards.py <apktool decoded services-magic directory>
Prints the smali_* directories (dex files) it changed, one per line.
"""
import os
import re
import sys

OEMNETD_PROXY = "com/android/internal/net/IOemNetd$Stub$Proxy.smali"

POWERCTL_FILES = [
    "com/android/server/rms/memreboot/MemRebootStatus.smali",
    "com/hihonor/server/security/behaviorcollect/HnBehaviorCollectManager.smali",
]

CTL_START_FILES = [
    "com/android/server/HwGeneralService.smali",
    "com/android/server/HwStorageManagerServiceEx$1$1.smali",
    "com/android/server/audio/HwAudioServiceEx.smali",
    "com/android/server/power/HwShutdownThreadImpl.smali",
]

RETURN_AT_ENTRY = [
    ("com/android/server/locksettings/HwSyntheticPasswordManager.smali",
     ".method protected weaverLinkToDeath()V", "V"),
    ("com/android/server/locksettings/HwSyntheticPasswordManager.smali",
     ".method public weaverPrepareWork(JI)V", "V"),
    ("com/hihonor/server/rme/hyperhold/SwapSpace.smali",
     ".method public initHyperholdSpace()V", "V"),
    ("com/hihonor/server/rme/hyperhold/SwapSpace.smali",
     ".method private connectVold()Z", "Z"),
]


def find_smali(root, rel):
    for name in sorted(os.listdir(root)):
        if name == "smali" or name.startswith("smali_"):
            p = os.path.join(root, name, rel)
            if os.path.isfile(p):
                return name, p
    return None, None


def guard_oemnetd_proxy(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()

    method_re = re.compile(r"(\.method [^\n]+\n)(.*?)(\n\.end method)", re.DOTALL)
    patched = 0

    def repl(m):
        nonlocal patched
        hdr, body, end = m.group(1), m.group(2), m.group(3)
        if "Landroid/os/IBinder;->transact(" not in body:
            return m.group(0)
        # Preserve .registers / .locals count >= 2
        reg_m = re.search(r"^    \.(registers|locals) (\d+)$", body, re.MULTILINE)
        if reg_m:
            kind, n = reg_m.group(1), int(reg_m.group(2))
            reg_line = f"    .{kind} {max(n, 2)}"
        else:
            reg_line = "    .locals 2"
        patched += 1
        new_body = (
            f"{reg_line}\n\n"
            f"    new-instance v0, Landroid/os/RemoteException;\n\n"
            f'    const-string v1, "OneOS: Honor IOemNetd blocked"\n\n'
            f"    invoke-direct {{v0, v1}}, Landroid/os/RemoteException;-><init>(Ljava/lang/String;)V\n\n"
            f"    throw v0"
        )
        return f"{hdr}{new_body}{end}"

    out = method_re.sub(repl, text)
    if patched == 0:
        sys.exit(f"{path}: found 0 IOemNetd Proxy transact methods")
    with open(path, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"honor_guards: blocked {patched} IOemNetd Proxy methods", file=sys.stderr)


def replace_string_literal(path, old, new):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    quoted_old = f'"{old}"'
    quoted_new = f'"{new}"'
    cnt = text.count(quoted_old)
    if cnt == 0:
        sys.exit(f"{path}: expected {quoted_old} at least once")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace(quoted_old, quoted_new))
    print(f"honor_guards: replaced {cnt}x {quoted_old} -> {quoted_new} in {os.path.basename(path)}", file=sys.stderr)


def stub_method(path, header, ret_type):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    pat = re.compile(re.escape(header) + r"\n(.*?)\n\.end method", re.DOTALL)
    matches = list(pat.finditer(text))
    if len(matches) != 1:
        sys.exit(f"{path}: expected {header!r} once, found {len(matches)}")
    m = matches[0]
    reg_m = re.search(r"^    \.(registers|locals) (\d+)$", m.group(1), re.MULTILINE)
    if reg_m:
        kind, n = reg_m.group(1), int(reg_m.group(2))
        reg_line = f"    .{kind} {max(n, 1)}"
    else:
        reg_line = "    .locals 1"
    if ret_type == "V":
        stub = f"{header}\n{reg_line}\n\n    return-void\n.end method"
    elif ret_type == "Z":
        stub = f"{header}\n{reg_line}\n\n    const/4 v0, 0x0\n\n    return v0\n.end method"
    else:
        sys.exit(f"unsupported return type {ret_type}")
    out = text[:m.start()] + stub + text[m.end():]
    with open(path, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"honor_guards: stubbed {header} in {os.path.basename(path)}", file=sys.stderr)


def main(root):
    changed_dirs = set()

    d, p = find_smali(root, OEMNETD_PROXY)
    if not p:
        sys.exit(f"missing {OEMNETD_PROXY}")
    guard_oemnetd_proxy(p)
    changed_dirs.add(d)

    for rel in POWERCTL_FILES:
        d, p = find_smali(root, rel)
        if not p:
            sys.exit(f"missing {rel}")
        replace_string_literal(p, "sys.powerctl", "oneos.guest.powerctl")
        changed_dirs.add(d)

    for rel in CTL_START_FILES:
        d, p = find_smali(root, rel)
        if not p:
            sys.exit(f"missing {rel}")
        replace_string_literal(p, "ctl.start", "oneos.guest.ctl.start")
        changed_dirs.add(d)

    for rel, hdr, rtype in RETURN_AT_ENTRY:
        d, p = find_smali(root, rel)
        if not p:
            sys.exit(f"missing {rel}")
        stub_method(p, hdr, rtype)
        changed_dirs.add(d)

    for d in sorted(changed_dirs):
        print(d)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
