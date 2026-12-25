#!/usr/bin/env python3
"""Patch an upstream fahadalijaved/OneOS checkout to support Honor MagicOS 11 overlays & runtime."""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def patch_display_mode_specs(oneos_root):
    p = os.path.join(oneos_root, "switcher", "patches", "display_mode_specs.py")
    with open(p, "r", encoding="utf-8") as f:
        s = f.read()
    if "HONOR_OLD" in s:
        print("display_mode_specs.py already patched")
        return

    anchor = "def main(path):"
    assert anchor in s, "missing main(path) in display_mode_specs.py"
    addition = '''
# Honor MagicOS 11 (Magic7 Pro PTP-AN10, Android 17):
# v0 = displayToken (IBinder), v7 = DesiredDisplayModeSpecs, v9 = TAG ("LocalDisplayAdapter"),
# v10 = DynamicDisplayInfo; v6 is immediately overwritten after :cond_af (mDevices), and v9 is
# overwritten/unused in both branches after the log, so v6 and v9 are the scratch registers.
HONOR_OLD = re.compile(r"""    const-string v0, "Desired display mode specs from SurfaceFlinger are null"

    invoke-static \\{v9, v0\\}, Landroid/util/Slog;->w\\(Ljava/lang/String;Ljava/lang/String;\\)I

    return-void
""")
HONOR_NEEDED = (
    re.compile(r"invoke-virtual \\{v\\d+, v0\\}, \\S+;->getDesiredDisplayModeSpecs\\(Landroid/os/IBinder;\\)"
               + re.escape(DS) + r"\\n\\n    move-result-object v7\\n(?:\\n|    \\.(?:line|local) [^\\n]*\\n)*    if-nez v7, "),
    re.compile(r"iput v6, v10, Landroid/view/SurfaceControl\\$DynamicDisplayInfo;->activeColorMode:I"),
)
NEW_HONOR = f"""    # OneOS: no mode specs from MagicOS SurfaceFlinger without Honor display
    # HALs; use the active mode with unrestricted ranges.
    const-string v6, "OneOS: desired display mode specs from SurfaceFlinger are null, using the active mode"

    invoke-static {{v9, v6}}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;)I

    new-instance v7, {DS}

    invoke-direct {{v7}}, {DS}-><init>()V

    iput-object v0, v7, {DS}->displayToken:Landroid/os/IBinder;

    iget v6, v10, Landroid/view/SurfaceControl$DynamicDisplayInfo;->activeDisplayModeId:I

    iput v6, v7, {DS}->defaultMode:I

    const v9, 0x7f800000    # +Infinity

{ranges_to_infinity_in("v7", "v6", "v9")}"""


'''
    s = s.replace(anchor, addition + anchor, 1)

    old_dispatch = """    if len(SAMSUNG_OLD.findall(smali)) == 1 and not OLD.findall(smali):"""
    new_dispatch = """    if len(HONOR_OLD.findall(smali)) == 1 and not OLD.findall(smali):
        for n in HONOR_NEEDED:
            if len(n.findall(smali)) != 1:
                sys.exit(f"{path}: Honor registers differ ({n.pattern[:60]}...)")
        with open(path, "w") as f:
            f.write(HONOR_OLD.sub(lambda m: NEW_HONOR, smali))
        print(f"patched {path} (Honor MagicOS 11 shape)")
        return
    if len(SAMSUNG_OLD.findall(smali)) == 1 and not OLD.findall(smali):"""
    assert old_dispatch in s, "missing SAMSUNG_OLD dispatch in display_mode_specs.py"
    s = s.replace(old_dispatch, new_dispatch, 1)

    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    print("Patched display_mode_specs.py")


def patch_make_overlays(oneos_root):
    p = os.path.join(oneos_root, "scripts", "make-overlays.sh")
    with open(p, "r", encoding="utf-8") as f:
        s = f.read()
    if "services-magic_patched.jar" in s:
        print("make-overlays.sh already patched")
        return

    # 1) Add services-magic.jar guard block right before vivo-services.jar block
    vivo_anchor = 'rm -f "$OUT/vivo-services_patched.jar"'
    assert vivo_anchor in s, "missing vivo-services anchor in make-overlays.sh"
    magic_block = '''# Honor MagicOS 11: services-magic.jar runs in system_server; guard IOemNetd,
# sys.powerctl, ctl.start, weaver and hyperhold swap against One UI's host.
rm -f "$OUT/services-magic_patched.jar"
if in_image /system/framework/services-magic.jar; then
    "$DEBUGFS" -R "dump /system/framework/services-magic.jar $WORK/services-magic.jar" "$IMG" 2>/dev/null
    java -jar "$APKTOOL" d -q -f -r -o "$WORK/magic" "$WORK/services-magic.jar"
    DIRS=$(python3 -I "$ROOT/switcher/patches/honor_guards.py" "$WORK/magic")
    java -jar "$APKTOOL" b -q -o "$WORK/magic-rebuilt.jar" "$WORK/magic"
    cp "$WORK/services-magic.jar" "$OUT/services-magic_patched.jar"
    for d in $DIRS; do
        DEX="$(echo "$d" | sed 's/^smali_//; s/^smali$/classes/').dex"
        rm -rf "$WORK/mdex" && mkdir -p "$WORK/mdex"
        unzip -q -o "$WORK/magic-rebuilt.jar" "$DEX" -d "$WORK/mdex"
        (cd "$WORK/mdex" && zip -q -0 "$OUT/services-magic_patched.jar" "$DEX")
        echo "built $OUT/services-magic_patched.jar (replaced $DEX)"
    done
    rm -rf "$WORK/magic" "$WORK/magic-rebuilt.jar" "$WORK/mdex" "$WORK/services-magic.jar"
fi

'''
    s = s.replace(vivo_anchor, magic_block + vivo_anchor, 1)

    # 2) Include services-magic_patched.jar in check-dex.py JARS loop
    old_jars = "vivo-services_patched.jar \\"
    new_jars = "vivo-services_patched.jar services-magic_patched.jar \\"
    assert old_jars in s, "missing check-dex JARS entry in make-overlays.sh"
    s = s.replace(old_jars, new_jars, 1)

    # 3) Include services-magic_patched.jar in guards.txt
    old_g_comment = '        [ -f "$OUT/vivo-services_patched.jar" ] && echo "# vivo:'
    new_g_comment = '        [ -f "$OUT/services-magic_patched.jar" ] && echo "# MagicOS: services-magic_patched.jar (patches/honor_guards.py: no IOemNetd/powerctl/ctl.start/weaver/hyperhold to One UI)"\n' + old_g_comment
    assert old_g_comment in s, "missing guards.txt vivo comment"
    s = s.replace(old_g_comment, new_g_comment, 1)

    old_g_sum = '            $([ -f vivo-services_patched.jar ] && echo vivo-services_patched.jar) \\'
    new_g_sum = '            $([ -f services-magic_patched.jar ] && echo services-magic_patched.jar) \\\n' + old_g_sum
    assert old_g_sum in s, "missing guards.txt vivo sha256sum"
    s = s.replace(old_g_sum, new_g_sum, 1)

    # 4) SurfaceFlinger: Honor MagicOS 11 (Magic7 Pro 11.0.0.125, sha1[:12]=0351adc04ff2)
    # 0x6281d4: bl AIBinder_getExtension; 0x6281fc: ldr x8, [sp, #0x20];
    # 0x628200: cbz x8, 0x628250 (+0x50, bytes 880200b4) -> b 0x628250 (14000014)
    # skips 0x62820c bl IQtiComposer3Client::fromBinder and falls back to plain IComposerClient.
    old_sf = 'if off is None:\n    sys.exit("surfaceflinger: unexpected build, not patching")'
    new_sf = '''HONOR_SF_SITES = {"0351adc04ff2": (0x628200, "880200b4", "14000014")}
hsf = HONOR_SF_SITES.get(hashlib.sha1(data).hexdigest()[:12])
if hsf:
    hoff, hold, hnew = hsf
    if data[hoff:hoff + 4] != bytes.fromhex(hold):
        sys.exit("surfaceflinger: unexpected bytes at %#x (Honor QTI), not patching" % hoff)
    data[hoff:hoff + 4] = bytes.fromhex(hnew)
    open(dst, "wb").write(data)
    print("built %s (Honor MagicOS 11 QTI composer client skipped at %#x)" % (dst, hoff))
    sys.exit(0)
if off is None:
    sys.exit("surfaceflinger: unexpected build, not patching")'''
    assert old_sf in s, "missing surfaceflinger off is None anchor in make-overlays.sh"
    s = s.replace(old_sf, new_sf, 1)

    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    print("Patched make-overlays.sh")


def patch_guest_prepare(oneos_root):
    p = os.path.join(oneos_root, "switcher", "assets", "guest_prepare.sh")
    with open(p, "r", encoding="utf-8") as f:
        s = f.read()
    if "services-magic_patched.jar" in s:
        print("guest_prepare.sh already patched")
        return

    # 1) Add services-magic_patched.jar to guards.txt required check
    old_need = '$2 == "vivo-services_patched.jar" ||'
    new_need = '$2 == "vivo-services_patched.jar" || $2 == "services-magic_patched.jar" ||'
    assert old_need in s, "missing vivo-services_patched.jar in guest_prepare.sh guards awk"
    s = s.replace(old_need, new_need, 1)

    # 2) Bind services-magic_patched.jar over /system/framework/services-magic.jar
    vivo_bind = 'VSJ="$ROOTFS/system/framework/vivo-services.jar"'
    assert vivo_bind in s, "missing VSJ bind block in guest_prepare.sh"
    magic_bind = '''# Honor MagicOS 11: services-magic.jar runs in system_server; its guarded build
# (patches/honor_guards.py) must be in place, or the guest does not start.
MSJ="$ROOTFS/system/framework/services-magic.jar"
if [ -e "$MSJ" ] || [ -L "$MSJ" ]; then
    if [ -f "$STAGE/services-magic_patched.jar" ] && [ -f "$MSJ" ] && [ ! -L "$MSJ" ] && [ ! -L "$ROOTFS/system/framework" ]; then
        $BB umount -l "$MSJ" 2>/dev/null || true
        $BB mount --bind "$STAGE/services-magic_patched.jar" "$MSJ"
    fi
    MJ=$(stat -c %d:%i "$MSJ" 2>/dev/null)
    if [ -z "$MJ" ] || [ "$MJ" != "$(stat -c %d:%i "$STAGE/services-magic_patched.jar" 2>/dev/null)" ] ||
        ! awk '/^#/ { next } $2 == "services-magic_patched.jar" { f = 1 } END { exit !f }' "$STAGE/guards.txt"; then
        echo "ERROR: the guarded services-magic.jar is not in place; not starting the guest"
        exit 3
    fi
    echo "Bound services-magic_patched.jar -> $MSJ"
fi

'''
    s = s.replace(vivo_bind, magic_bind + vivo_bind, 1)

    # 3) Treat services-magic.jar like vivo-services.jar for DDC_LIGHTS=0
    old_ddc = '[ -e "$ROOTFS/system/framework/vivo-services.jar" ]; } && DDC_LIGHTS=0'
    new_ddc = '[ -e "$ROOTFS/system/framework/vivo-services.jar" ] || [ -e "$ROOTFS/system/framework/services-magic.jar" ]; } && DDC_LIGHTS=0'
    if old_ddc in s:
        s = s.replace(old_ddc, new_ddc, 1)

    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    print("Patched guest_prepare.sh")


def patch_oneos_switch(oneos_root):
    # Do not kill libtimer.so (used by S24 KDP/umhpipe rooting tool — sending SIGKILL
    # triggers free_pipe_info+0x74/0xf4 kernel panic on exit).
    p = os.path.join(oneos_root, "switcher", "assets", "oneos_switch.sh")
    with open(p, "r", encoding="utf-8") as f:
        s = f.read()
    if "# OneOS-MagicOS11: keep libtimer.so alive" in s:
        print("oneos_switch.sh already patched (libtimer.so)")
        return

    old_preflight = '''TT=$(timer_tools)
if [ -n "$TT" ]; then'''
    new_preflight = '''# OneOS-MagicOS11: keep libtimer.so alive (S24 KDP root helper panics in free_pipe_info if killed)
TT=""
if [ -n "$TT" ]; then'''
    assert old_preflight in s, "missing preflight TT=$(timer_tools) in oneos_switch.sh"
    s = s.replace(old_preflight, new_preflight, 1)

    old_watcher = '            for tp in \\$($BB ls -ln /proc/[0-9]*/exe 2>/dev/null | $BB awk \'/ -> .*\\/libtimer[.]so( \\(deleted\\))?$/ { p = \\$0; sub(/^.*\\/proc\\//, \\"\\", p); sub(/\\/exe -> .*/, \\"\\", p); if (p ~ /^[0-9]+\\$/) print p }\'); do'
    new_watcher = '            # OneOS-MagicOS11: keep libtimer.so alive in watcher too\n            for tp in ""; do [ -n "$tp" ] || continue'
    assert old_watcher in s, "missing watcher libtimer.so loop in oneos_switch.sh"
    s = s.replace(old_watcher, new_watcher, 1)

    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    print("Patched oneos_switch.sh (do not kill libtimer.so)")


def patch_jumbo_matchers(oneos_root):
    # 1) guest_power_guards.py: MagicOS services.jar uses const-string (not /jumbo) in PowerManagerService
    p1 = os.path.join(oneos_root, "switcher", "patches", "guest_power_guards.py")
    with open(p1, "r", encoding="utf-8") as f:
        s1 = f.read()
    old1 = r"""pattern = re.compile(r'const-string/jumbo (v\d+), "sys\.powerctl"')"""
    new1 = r"""pattern = re.compile(r'const-string(?:/jumbo)? (v\d+), "sys\.powerctl"')"""
    if old1 in s1:
        s1 = s1.replace(old1, new1, 1)
        with open(p1, "w", encoding="utf-8") as f:
            f.write(s1)
        print("Patched guest_power_guards.py (const-string optional /jumbo)")

    # 2) guest_no_weaver.py: tolerate const-string vs const-string/jumbo in isSecureHwAvailable
    p2 = os.path.join(oneos_root, "switcher", "patches", "guest_no_weaver.py")
    with open(p2, "r", encoding="utf-8") as f:
        s2 = f.read()
    old2 = 'body = [x.strip() for x in lines[i + 1:e] if x.strip()]'
    new2 = 'body = [x.strip().replace("const-string ", "const-string/jumbo ") for x in lines[i + 1:e] if x.strip()]'
    if old2 in s2:
        s2 = s2.replace(old2, new2, 1)
        with open(p2, "w", encoding="utf-8") as f:
            f.write(s2)
        print("Patched guest_no_weaver.py (const-string optional /jumbo)")

    # 3) guest_no_new_users.py: tolerate const-string vs const-string/jumbo in PRECREATE_STUB
    p3 = os.path.join(oneos_root, "switcher", "patches", "guest_no_new_users.py")
    with open(p3, "r", encoding="utf-8") as f:
        s3 = f.read()
    old3 = 'PRECREATE_STUB = ('
    if old3 in s3 and 'replace("const-string ", "const-string/jumbo ")' not in s3:
        s3 = s3.replace(
            'if tuple(body) == PRECREATE_STUB:',
            'if tuple(x.replace("const-string ", "const-string/jumbo ") for x in body) == PRECREATE_STUB:',
        )
        with open(p3, "w", encoding="utf-8") as f:
            f.write(s3)
        print("Patched guest_no_new_users.py (const-string optional /jumbo)")


    # 4) guest_storage_guards.py: MagicOS UserDataPreparer calls HwPackageManagerServiceUtils.reportPmsPrepareUserDataFailed
    p4 = os.path.join(oneos_root, "switcher", "patches", "guest_storage_guards.py")
    with open(p4, "r", encoding="utf-8") as f:
        s4 = f.read()
    old4 = '    if wipes != 1:\n        sys.exit(f"UserDataPreparer: expected one rebootPromptAndWipeUserData call, found {wipes}")'
    new4 = '''    if wipes == 0:
        hw_wipe = re.compile(r"^(\\s*)invoke-static \\{[vp]\\d+\\}, Lcom/android/server/pm/HwPackageManagerServiceUtils;->reportPmsPrepareUserDataFailed\\(Landroid/content/Context;\\)V$")
        for i, line in enumerate(lines):
            hm = hw_wipe.match(line)
            if hm:
                lines[i] = f"{hm.group(1)}# OneOS: Honor reportPmsPrepareUserDataFailed blocked"
                wipes += 1
    if wipes != 1:
        sys.exit(f"UserDataPreparer: expected one rebootPromptAndWipeUserData call, found {wipes}")'''
    if old4 in s4 and "reportPmsPrepareUserDataFailed" not in s4:
        s4 = s4.replace(old4, new4, 1)
        with open(p4, "w", encoding="utf-8") as f:
            f.write(s4)
        print("Patched guest_storage_guards.py (Honor UserDataPreparer)")


    # 5) guest_no_apex_installs.py: guard Honor's HEP methods (getInstalledHep, installHep, uninstallHep)
    p5 = os.path.join(oneos_root, "switcher", "patches", "guest_no_apex_installs.py")
    with open(p5, "r", encoding="utf-8") as f:
        s5 = f.read()
    old5_early = '    if sig in RETURN_FALSE:\n        return 2, head + log + ["    const/4 v0, 0x0", "", "    return v0", ""]'
    new5_early = '''    if sig in RETURN_FALSE:
        return 2, head + log + ["    const/4 v0, 0x0", "", "    return v0", ""]
    if sig == "getInstalledHep(I)Ljava/util/List;":
        return 2, head + log + ["    invoke-static {}, Ljava/util/Collections;->emptyList()Ljava/util/List;", "", "    move-result-object v0", "", "    return-object v0", ""]
    if sig in ("installHep(Ljava/lang/String;)I", "uninstallHep(Ljava/lang/String;I)I"):
        return 2, head + log + ["    const/4 v0, -0x1", "", "    return v0", ""]'''
    old5_loop = '    for line in lines:\n        if line.startswith(".method "):'
    new5_loop = '''    for hsig in ("getInstalledHep(I)Ljava/util/List;", "installHep(Ljava/lang/String;)I", "uninstallHep(Ljava/lang/String;I)I"):
        if hsig in impl and hsig not in targets:
            targets = tuple(targets) + (hsig,)
    for line in lines:
        if line.startswith(".method "):'''
    if old5_early in s5 and "getInstalledHep" not in s5:
        s5 = s5.replace(old5_early, new5_early, 1)
        assert old5_loop in s5, "missing method scan loop in guest_no_apex_installs.py"
        s5 = s5.replace(old5_loop, new5_loop, 1)
        with open(p5, "w", encoding="utf-8") as f:
            f.write(s5)
        print("Patched guest_no_apex_installs.py (Honor HEP methods)")


    # 6) guest_app_id_offset.py: Honor MagicOS 11 AppIdSettingMap (HnReserveUidsHelper + retryNewUserIdLPw)
    p6 = os.path.join(oneos_root, "switcher", "patches", "guest_app_id_offset.py")
    with open(p6, "r", encoding="utf-8") as f:
        s6 = f.read()
    old6 = '''    if not code:
        code = VIVO.fullmatch("\\n".join(instructions(lines[i + 2:end])))
        if not code:
            sys.exit(f"{rel}: acquireAndRegisterNewAppId is not the expected scan-then-append loop "
                     "(index = mFirstAvailableAppId - 10000, bound 9999, -1 when full), nor vivo's form; not patched")
        vivo(lines, i, end, code, rel)'''
    new6 = '''    honor = False
    if not code:
        code = VIVO.fullmatch("\\n".join(instructions(lines[i + 2:end])))
        if code:
            vivo(lines, i, end, code, rel)
        else:
            body_text = "\\n".join(lines[i + 2:end])
            if ("HnReserveUidsHelper;->getReservedUidForPackage(Ljava/lang/Object;)I" in body_text
                    and "->mFirstAvailableAppId:I" in body_text
                    and "->retryNewUserIdLPw(Lcom/android/server/pm/SettingBase;)I" in body_text):
                honor = True
                # Disable Honor reserved UID lookup (< 15000) and full-table retryNewUserIdLPw fallback
                res_re = re.compile(r"invoke-virtual \\{[vp]\\d+, [vp]\\d+\\}, Lcom/android/server/pm/HnReserveUidsHelper;->getReservedUidForPackage\\(Ljava/lang/Object;\\)I")
                retry_re = re.compile(r"invoke-direct \\{[vp]\\d+, [vp]\\d+\\}, Lcom/android/server/pm/AppIdSettingMap;->retryNewUserIdLPw\\(Lcom/android/server/pm/SettingBase;\\)I")
                for k in range(i + 2, end):
                    if res_re.search(lines[k]):
                        lines[k] = "    # OneOS: skip Honor reserved UIDs (< 15000)"
                        for k2 in range(k + 1, min(k + 5, end)):
                            mr = re.match(r"^(\\s*)move-result ([vp]\\d+)$", lines[k2])
                            if mr:
                                lines[k2] = f"{mr.group(1)}const/4 {mr.group(2)}, -0x1"
                                break
                    elif retry_re.search(lines[k]):
                        lines[k] = "    # OneOS: never rescan below 15000 when full"
                        for k2 in range(k + 1, min(k + 5, end)):
                            mr = re.match(r"^(\\s*)move-result ([vp]\\d+)$", lines[k2])
                            if mr:
                                lines[k2] = f"{mr.group(1)}const/4 {mr.group(2)}, -0x1"
                                break
                print(f"{rel}: Honor MagicOS 11 form: reserved UIDs & retryNewUserIdLPw disabled", file=sys.stderr)
            else:
                sys.exit(f"{rel}: acquireAndRegisterNewAppId is not the expected scan-then-append loop "
                         "(index = mFirstAvailableAppId - 10000, bound 9999, -1 when full), nor vivo's form; not patched")'''
    old6_print = '''    else:
        print(f"{rel}: loop index {code['i']} from mFirstAvailableAppId, size {code['size']}, "
              f"returns {code['r1']} / {code['r2']} / -1 in {code['m']}", file=sys.stderr)'''
    new6_print = '''    elif not honor:
        print(f"{rel}: loop index {code['i']} from mFirstAvailableAppId, size {code['size']}, "
              f"returns {code['r1']} / {code['r2']} / -1 in {code['m']}", file=sys.stderr)'''
    if old6 in s6 and "HnReserveUidsHelper" not in s6:
        s6 = s6.replace(old6, new6, 1)
        assert old6_print in s6, "missing print anchor in guest_app_id_offset.py"
        s6 = s6.replace(old6_print, new6_print, 1)
        with open(p6, "w", encoding="utf-8") as f:
            f.write(s6)
        print("Patched guest_app_id_offset.py (Honor MagicOS 11)")


    # 7) guest_fp_own.py: Honor uses Lvendor/honor/hardware/biometrics/fingerprint/IFingerprint;->createSession
    p7 = os.path.join(oneos_root, "switcher", "patches", "guest_fp_own.py")
    with open(p7, "r", encoding="utf-8") as f:
        s7 = f.read()
    old7 = (
        '                      r"Landroid/hardware/biometrics/fingerprint/IFingerprint;->createSession\\(IIL"\n'
        '                      r"android/hardware/biometrics/fingerprint/ISessionCallback;\\)"\n'
        '                      r"Landroid/hardware/biometrics/fingerprint/ISession;$"'
    )
    new7 = (
        '                      r"L(?:android|vendor/honor)/hardware/biometrics/fingerprint/IFingerprint;->createSession\\(IIL"\n'
        '                      r"android/hardware/biometrics/fingerprint/ISessionCallback;\\)"\n'
        '                      r"L(?:android|vendor/honor)/hardware/biometrics/fingerprint/ISession;$"'
    )
    if old7 in s7:
        s7 = s7.replace(old7, new7, 1)
        with open(p7, "w", encoding="utf-8") as f:
            f.write(s7)
        print("Patched guest_fp_own.py (Honor IFingerprint)")

    # 8) guest_no_native_services.py: Honor MagicOS 11 calls ProcessList;->startProcessLocked directly
    p8 = os.path.join(oneos_root, "switcher", "patches", "guest_no_native_services.py")
    with open(p8, "r", encoding="utf-8") as f:
        s8 = f.read()
    old8 = 'START = re.compile(r"^\\s*invoke-virtual(/range)? \\{([^}]*)\\}, Lcom/android/server/am/ActivityManagerService;->"'
    new8 = 'START = re.compile(r"^\\s*invoke-virtual(/range)? \\{([^}]*)\\}, Lcom/android/server/am/(?:ActivityManagerService|ProcessList);->"'
    if old8 in s8:
        s8 = s8.replace(old8, new8, 1)
        with open(p8, "w", encoding="utf-8") as f:
            f.write(s8)
        print("Patched guest_no_native_services.py (Honor ProcessList.startProcessLocked)")

    # 9) camera_public_ids.py: MagicOS 11 extractCameraIdListLocked stores cameraId in v{locals-1};
    # bump .locals by 1 when safe so we have a fresh scratch register.
    p9 = os.path.join(oneos_root, "switcher", "patches", "camera_public_ids.py")
    with open(p9, "r", encoding="utf-8") as f:
        s9 = f.read()
    old9 = '''    locals_m = re.search(r"\\.locals (\\d+)", body)
    scratch = int(locals_m.group(1)) - 1
    if scratch < 0 or f"v{scratch}" == reg:
        sys.exit("camera_public_ids: no scratch register")'''
    new9 = '''    locals_m = re.search(r"\\.locals (\\d+)", body)
    locals_n = int(locals_m.group(1))
    scratch = locals_n - 1
    if scratch < 0 or f"v{scratch}" == reg:
        if locals_n < 12:
            body = body[:locals_m.start(1)] + str(locals_n + 1) + body[locals_m.end(1):]
            m = list(ADD.finditer(body))[0]
            scratch = locals_n
        else:
            sys.exit("camera_public_ids: no scratch register")'''
    if old9 in s9:
        s9 = s9.replace(old9, new9, 1)
        with open(p9, "w", encoding="utf-8") as f:
            f.write(s9)
        print("Patched camera_public_ids.py (bump .locals when reg == v{locals-1})")

    # 10) pixel_camera_native.py: Honor MagicOS 11 adds vendor ICameraService methods
    # setCommand (23, void), getRequestQueueSize (24, status), isLightStrapCaseOn (25, status)
    p10 = os.path.join(oneos_root, "switcher", "patches", "pixel_camera_native.py")
    with open(p10, "r", encoding="utf-8") as f:
        s10 = f.read()
    old10a = '    "injectSessionParamsN", "notifyPrewarmId", "warmUp", "updateOutputConfigurations",'
    new10a = '    "injectSessionParamsN", "notifyPrewarmId", "warmUp", "updateOutputConfigurations", "setCommand",'
    old10b = '                     "queryDeviceState"}'
    new10b = '                     "queryDeviceState", "getRequestQueueSize", "isLightStrapCaseOn"}'
    if old10a in s10 and '"setCommand"' not in s10:
        s10 = s10.replace(old10a, new10a, 1)
        assert old10b in s10, "missing GUEST_ONLY_STATUS anchor in pixel_camera_native.py"
        s10 = s10.replace(old10b, new10b, 1)
        with open(p10, "w", encoding="utf-8") as f:
            f.write(s10)
        print("Patched pixel_camera_native.py (Honor ICameraService vendor methods)")


def main(oneos_root):
    shutil.copy2(
        os.path.join(HERE, "honor_guards.py"),
        os.path.join(oneos_root, "switcher", "patches", "honor_guards.py"),
    )
    print("Copied honor_guards.py")
    patch_display_mode_specs(oneos_root)
    patch_jumbo_matchers(oneos_root)
    patch_make_overlays(oneos_root)
    patch_guest_prepare(oneos_root)
    patch_oneos_switch(oneos_root)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: patch_oneos_for_magicos11.py <OneOS checkout dir>")
    main(sys.argv[1])
