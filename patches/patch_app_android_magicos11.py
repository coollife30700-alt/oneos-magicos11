#!/usr/bin/env python3
"""Patch an upstream fahadalijaved/OneOS checkout's app-android/ to register MagicOS 11."""
import os
import re
import shutil
import sys


def parse_kv(path):
    out = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def parse_sha_list(path):
    entries = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(\S+)$", line)
            if m:
                entries[m.group(2)] = m.group(1).lower()
    return entries


def parse_sizes(path):
    out = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) == 2:
                out[parts[0].lower()] = int(parts[1])
    return out


def file_role(name, guarded_names):
    if name in guarded_names:
        if name.endswith(".jar"):
            return "FileRole.GUARD_JAR"
        if name.endswith(".so"):
            return "FileRole.GUARD_LIBRARY"
        return "FileRole.GUARD_EXECUTABLE"
    if name == "guards.txt":
        return "FileRole.GUARDS"
    if name == "surfaceflinger_patched":
        return "FileRole.SURFACEFLINGER"
    if name == "OneOSGuest.apk":
        return "FileRole.GUEST_APP"
    if name == "oneos-telephony.jar":
        return "FileRole.INJECTION_JAR"
    if name == "oneos-telephony.sha256":
        return "FileRole.INJECTION_SHA256"
    if name.endswith("_payload.img"):
        return "FileRole.APEX_PAYLOAD"
    if name.startswith("OneOS") and name.endswith(".apk"):
        return "FileRole.RRO"
    if name.endswith(".jar"):
        return "FileRole.FRAMEWORK_JAR"
    return "FileRole.GUEST_FIX"


def replace_once(path, old, new, label):
    with open(path, "r", encoding="utf-8") as f:
        s = f.read()
    assert old in s, f"Anchor not found for {label} in {path}"
    assert s.count(old) == 1, f"Anchor appeared {s.count(old)} times for {label} in {path}"
    s = s.replace(old, new, 1)
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)
    print(f"Patched {os.path.basename(path)} ({label})")


def patch_images(oneos_root, gsi, has_gms_payload):
    p = os.path.join(
        oneos_root,
        "app-android", "core", "model", "src", "main", "kotlin",
        "com", "fahadali", "oneos", "core", "model", "Images.kt",
    )
    replace_once(
        p,
        "enum class SystemFamily { COLOROS, PIXEL, INFINITYX, HYPEROS, NOTHING, OXYGENOS, ORIGINOS, LINEAGE, ONEUI, PIXELOS, MOTOROLA }",
        "enum class SystemFamily { COLOROS, PIXEL, INFINITYX, HYPEROS, NOTHING, OXYGENOS, ORIGINOS, LINEAGE, ONEUI, PIXELOS, MOTOROLA, MAGICOS }",
        "SystemFamily.MAGICOS",
    )
    replace_once(
        p,
        '    const val ID_HELLOUI17 = "helloui17-wukong"',
        '    const val ID_HELLOUI17 = "helloui17-wukong"\n    const val ID_MAGICOS11 = "magicos11-magic7pro"',
        "ID_MAGICOS11",
    )
    gms_bool = "true" if has_gms_payload else "false"
    magicos_def = f'''    val MAGICOS11 = ImageRef(
        id = ID_MAGICOS11,
        label = "MagicOS 11, Honor Magic7 Pro build",
        shortName = "MagicOS 11",
        name = "MagicOS 11",
        variant = null,
        blurb = "Honor's MagicOS 11 (Android 17) from the Magic7 Pro (11.0.0.125). Experimental community port.",
        downloadUrl = "https://github.com/coollife30700-alt/oneos-magicos11/releases/tag/stage1-magicos11-ptpn49",
        sdk = 37,
        buildId = "CP2A.260605.016",
        gzName = "OneOS_MagicOS11_Magic7Pro_1100125_raw.img.gz",
        gzBytes = {int(gsi["GZ_BYTES"])}L,
        gzSha256 = "{gsi["GZ_SHA256"].lower()}",
        rawBytes = {int(gsi["RAW_BYTES"])}L,
        rawSha256 = "{gsi["RAW_SHA256"].lower()}",
        testedOn = null,
        cpuRequired = emptyList(),
        cpuUsedByApps = emptyList(),
        googleServices = {gms_bool},
        presentsGms = {gms_bool},
        family = SystemFamily.MAGICOS,
    )

    val ALL: List<ImageRef> = listOf('''
    replace_once(p, "    val ALL: List<ImageRef> = listOf(", magicos_def, "MAGICOS11 ImageRef")
    replace_once(p, "PIXEL18_PANTHER, HELLOUI17)", "PIXEL18_PANTHER, HELLOUI17, MAGICOS11)", "Images.ALL")


def patch_package_sets(oneos_root, set_entries, guarded_names, sizes_map):
    p = os.path.join(
        oneos_root,
        "app-android", "core", "model", "src", "main", "kotlin",
        "com", "fahadali", "oneos", "core", "model", "PackageSets.kt",
    )
    replace_once(
        p,
        '    const val ID_HELLOUI17 = "helloui17"',
        '    const val ID_HELLOUI17 = "helloui17"\n    const val ID_MAGICOS11 = "magicos11"',
        "ID_MAGICOS11",
    )
    total_bytes = sum(sizes_map.get(h, 0) for h in set_entries.values())
    has_guest_app = "OneOSGuest.apk" in set_entries
    pkg_lines = []
    for name in sorted(set_entries.keys()):
        role = file_role(name, guarded_names)
        pkg_lines.append(f'            PackageFile("{name}", {role}),')
    files_block = "\n".join(pkg_lines)
    magicos_set = f'''    val MAGICOS11 = PackageSet(
        id = ID_MAGICOS11,
        imageId = Images.ID_MAGICOS11,
        sourceDir = "out/overlays_magicos11",
        files = listOf(
{files_block}
        ),
        omitted = listOf(TETHERING),
        approxBytes = {total_bytes}L,
        hasReturnApp = {"true" if has_guest_app else "false"},
    )

    val ALL: List<PackageSet> = listOf('''
    replace_once(p, "    val ALL: List<PackageSet> = listOf(", magicos_set, "MAGICOS11 PackageSet")
    replace_once(p, "ORIGINOS_A16, HELLOUI17)", "ORIGINOS_A16, HELLOUI17, MAGICOS11)", "PackageSets.ALL")


def patch_profiles(oneos_root):
    p = os.path.join(
        oneos_root,
        "app-android", "core", "model", "src", "main", "kotlin",
        "com", "fahadali", "oneos", "core", "model", "Profiles.kt",
    )
    old_fn = '''    private fun withHelloUi(p: PhoneProfile, choices: List<ImageChoice>, after: String): PhoneProfile {
        var c = choices
        if (c.none { it.imageId == Images.ID_HELLOUI17 }) {
            val i = c.indexOfFirst { it.imageId == after } + 1
            c = c.subList(0, i) + ImageChoice(Images.ID_HELLOUI17, PackageSets.ID_HELLOUI17, tested = false) + c.subList(i, c.size)
        }
        return if (c == p.choices) p else p.copy(choices = c)
    }'''
    new_fn = '''    private fun withHelloUi(p: PhoneProfile, choices: List<ImageChoice>, after: String): PhoneProfile {
        var c = choices
        if (c.none { it.imageId == Images.ID_HELLOUI17 }) {
            val i = c.indexOfFirst { it.imageId == after } + 1
            c = c.subList(0, i) + ImageChoice(Images.ID_HELLOUI17, PackageSets.ID_HELLOUI17, tested = false) + c.subList(i, c.size)
        }
        if (c.none { it.imageId == Images.ID_MAGICOS11 }) {
            val i = c.indexOfFirst { it.imageId == Images.ID_HELLOUI17 } + 1
            c = c.subList(0, i) + ImageChoice(Images.ID_MAGICOS11, PackageSets.ID_MAGICOS11, tested = false) + c.subList(i, c.size)
        }
        return if (c == p.choices) p else p.copy(choices = c)
    }'''
    replace_once(p, old_fn, new_fn, "withHelloUi + MagicOS 11")


def patch_artwork_framing(oneos_root):
    p = os.path.join(
        oneos_root,
        "app-android", "core", "model", "src", "main", "kotlin",
        "com", "fahadali", "oneos", "core", "model", "ArtworkFraming.kt",
    )
    replace_once(
        p,
        "        SystemFamily.MOTOROLA -> if (wide) Heading(0f, .31f, .98f, .79f) else Heading(0f, .42f, 1f, .73f)",
        "        SystemFamily.MOTOROLA -> if (wide) Heading(0f, .31f, .98f, .79f) else Heading(0f, .42f, 1f, .73f)\n"
        "        SystemFamily.MAGICOS -> if (wide) Heading(.15f, .18f, .85f, .58f) else Heading(.12f, .18f, .88f, .58f)",
        "SystemFamily.MAGICOS",
    )


def patch_stage_status(oneos_root):
    p = os.path.join(
        oneos_root,
        "app-android", "core", "root", "src", "main", "kotlin",
        "com", "fahadali", "oneos", "core", "root", "StageStatus.kt",
    )
    replace_once(p, "    MOTOROLA,\n    OTHER,", "    MOTOROLA,\n    MAGICOS,\n    OTHER,", "GuestData.MAGICOS")
    replace_once(
        p,
        "            MOTOROLA -> SystemFamily.MOTOROLA",
        "            MOTOROLA -> SystemFamily.MOTOROLA\n            MAGICOS -> SystemFamily.MAGICOS",
        "GuestData.family MAGICOS",
    )
    replace_once(
        p,
        "guest == GuestData.OXYGENOS || guest == GuestData.ORIGINOS || guest == GuestData.PIXELOS || guest == GuestData.MOTOROLA ->",
        "guest == GuestData.OXYGENOS || guest == GuestData.ORIGINOS || guest == GuestData.PIXELOS || guest == GuestData.MOTOROLA || guest == GuestData.MAGICOS ->",
        "beginModes MAGICOS",
    )
    replace_once(
        p,
        '                guestLines.any { it == "packages $MOTOROLA_WORD" } -> GuestData.MOTOROLA',
        '                guestLines.any { it == "packages $MOTOROLA_WORD" } -> GuestData.MOTOROLA\n'
        '                guestLines.any { it == "packages $MAGICOS_WORD" } -> GuestData.MAGICOS',
        "parse guest MAGICOS",
    )
    replace_once(
        p,
        '        const val MOTOROLA_WORD = "com.motorola."',
        '        const val MOTOROLA_WORD = "com.motorola."\n        const val MAGICOS_WORD = "com.hihonor."',
        "MAGICOS_WORD",
    )


def patch_ui(oneos_root):
    # Copy dedicated MagicOS 11 artwork drawables
    art_src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "artwork")
    res_dir = os.path.join(oneos_root, "app-android", "app", "src", "full", "res")
    shutil.copy2(
        os.path.join(art_src, "os_magicos.webp"),
        os.path.join(res_dir, "drawable-nodpi", "os_magicos.webp"),
    )
    shutil.copy2(
        os.path.join(art_src, "os_magicos_header.webp"),
        os.path.join(res_dir, "drawable-nodpi", "os_magicos_header.webp"),
    )
    shutil.copy2(
        os.path.join(art_src, "os_magicos_header.webp"),
        os.path.join(res_dir, "drawable-w600dp-h480dp-nodpi", "os_magicos.webp"),
    )
    print("Copied MagicOS 11 artwork drawables (os_magicos.webp, os_magicos_header.webp)")

    p_art = os.path.join(
        oneos_root,
        "app-android", "app", "src", "full", "kotlin",
        "com", "fahadali", "oneos", "ui", "OsArtworkView.kt",
    )
    replace_once(
        p_art,
        "        SystemFamily.MOTOROLA -> R.drawable.os_helloui\n",
        "        SystemFamily.MOTOROLA -> R.drawable.os_helloui\n        SystemFamily.MAGICOS -> R.drawable.os_magicos\n",
        "bind MAGICOS artwork",
    )
    replace_once(
        p_art,
        "            R.drawable.os_helloui -> SystemFamily.MOTOROLA\n",
        "            R.drawable.os_helloui -> SystemFamily.MOTOROLA\n            R.drawable.os_magicos -> SystemFamily.MAGICOS\n",
        "bindArtwork MAGICOS family",
    )
    replace_once(
        p_art,
        "            SystemFamily.MOTOROLA -> R.drawable.os_helloui_header\n",
        "            SystemFamily.MOTOROLA -> R.drawable.os_helloui_header\n            SystemFamily.MAGICOS -> R.drawable.os_magicos_header\n",
        "header MAGICOS artwork",
    )

    p_sys = os.path.join(
        oneos_root,
        "app-android", "app", "src", "full", "kotlin",
        "com", "fahadali", "oneos", "ui", "SystemsActivity.kt",
    )
    replace_once(
        p_sys,
        "        val helloUi = Images.HELLOUI17",
        "        val helloUi = Images.HELLOUI17\n        val magicOs = Images.MAGICOS11",
        "magicOs val",
    )
    replace_once(
        p_sys,
        "            CatalogEntry(hyperGlobal.shortName, hyperGlobal, R.drawable.os_hyperos_global, true).takeIf { available.any { it.id == hyperGlobal.id } },",
        "            CatalogEntry(magicOs.name, magicOs, R.drawable.os_magicos, available.any { it.id == magicOs.id }),\n"
        "            CatalogEntry(hyperGlobal.shortName, hyperGlobal, R.drawable.os_hyperos_global, true).takeIf { available.any { it.id == hyperGlobal.id } },",
        "CatalogEntry magicOs first",
    )

    p_car = os.path.join(
        oneos_root,
        "app-android", "app", "src", "full", "kotlin",
        "com", "fahadali", "oneos", "ui", "CarouselSelection.kt",
    )
    replace_once(
        p_car,
        ".getOrDefault(SystemFamily.COLOROS)",
        ".getOrDefault(SystemFamily.MAGICOS)",
        "default carousel card MAGICOS",
    )

    # Fix ACCESS_NETWORK_STATE SecurityException in ImageFetcher.online() and add automatic
    # 5-part GitHub Release download for MagicOS 11 so "Download in OneOS" works in one tap!
    p_fetch = os.path.join(
        oneos_root,
        "app-android", "app", "src", "full", "kotlin",
        "com", "fahadali", "oneos", "session", "ImageFetcher.kt",
    )
    replace_once(
        p_fetch,
        '    fun sourceName(code: String): String = if (code == DownloadSources.SF) "SourceForge" else "Hugging Face"',
        '    fun sourceName(code: String): String = when (code) {\n'
        '        "gh" -> "GitHub"\n'
        '        DownloadSources.SF -> "SourceForge"\n'
        '        else -> "Hugging Face"\n'
        '    }',
        "ImageFetcher sourceName GitHub",
    )
    replace_once(
        p_fetch,
        '''    private fun online(app: Context): Boolean {
        val cm = app.getSystemService(ConnectivityManager::class.java) ?: return true
        return cm.activeNetwork != null
    }''',
        '''    private fun online(app: Context): Boolean = runCatching {
        val cm = app.getSystemService(ConnectivityManager::class.java) ?: return true
        cm.activeNetwork != null
    }.getOrDefault(true)''',
        "ImageFetcher online safe without ACCESS_NETWORK_STATE",
    )
    replace_once(
        p_fetch,
        '''        progress(Progress(Phase.PICKING, part.length(), image.gzBytes))
        val order = pickSources(app, image, cancelled)
        downloadFrom(app, image, part, order, cancelled, connections, progress)''',
        '''        progress(Progress(Phase.PICKING, part.length(), image.gzBytes))
        if (image.id == com.fahadali.oneos.core.model.Images.ID_MAGICOS11) {
            downloadMagicOsParts(app, image, part, cancelled, connections, progress)
        } else {
            val order = pickSources(app, image, cancelled)
            downloadFrom(app, image, part, order, cancelled, connections, progress)
        }''',
        "ImageFetcher MagicOS 11 multi-part download hook",
    )
    replace_once(
        p_fetch,
        "    private fun diskFull(app: Context, e: IOException): Boolean =",
        '''    private fun downloadMagicOsParts(
        app: Context, image: ImageRef, part: File,
        cancelled: () -> Boolean, connections: MutableSet<HttpURLConnection>, progress: (Progress) -> Unit,
    ) {
        val base = "https://github.com/coollife30700-alt/oneos-magicos11/releases/download/stage1-magicos11-ptpn49/" +
            "OneOS_MagicOS11_Magic7Pro_1100125_raw.img.gz."
        val parts = listOf(
            "part00" to 1_887_436_800L,
            "part01" to 1_887_436_800L,
            "part02" to 1_887_436_800L,
            "part03" to 1_887_436_800L,
            "part04" to 25_601_524L,
        )
        val meter = ByteMeter()
        var lastPush = 0L
        var partStart = 0L
        for ((suffix, partLen) in parts) {
            val partEnd = partStart + partLen
            if (part.length() >= partEnd) {
                partStart = partEnd
                continue
            }
            var last: Exception? = null
            var ok = false
            for (attempt in 1..5) {
                if (cancelled()) throw Failed("stopped")
                val have = part.length()
                val localOff = have - partStart
                if (localOff >= partLen) { ok = true; break }
                progress(Progress(Phase.DOWNLOADING, have, image.gzBytes, meter.speed(), meter.etaSeconds(image.gzBytes, have), "gh", false))
                val c = java.net.URL(base + suffix).openConnection() as HttpURLConnection
                c.connectTimeout = 30_000
                c.readTimeout = 45_000
                c.instanceFollowRedirects = true
                if (localOff > 0L) c.setRequestProperty("Range", "bytes=$localOff-")
                connections.add(c)
                try {
                    val code = c.responseCode
                    if (localOff > 0L && code != HttpURLConnection.HTTP_PARTIAL) {
                        throw IOException("HTTP $code on resume of $suffix")
                    }
                    if (localOff == 0L && code !in 200..299) {
                        throw IOException("HTTP $code on $suffix")
                    }
                    var written = have
                    java.io.RandomAccessFile(part, "rw").use { raf ->
                        raf.seek(written)
                        c.inputStream.use { inp ->
                            val buf = ByteArray(1 shl 17)
                            while (true) {
                                if (cancelled()) throw Failed("stopped")
                                val n = inp.read(buf)
                                if (n < 0) break
                                raf.write(buf, 0, n)
                                written += n
                                val now = SystemClock.elapsedRealtime()
                                meter.add(now, written)
                                if (now - lastPush >= 250 || written == partEnd) {
                                    lastPush = now
                                    progress(Progress(Phase.DOWNLOADING, written, image.gzBytes, meter.speed(), meter.etaSeconds(image.gzBytes, written), "gh", false))
                                }
                            }
                        }
                    }
                    if (part.length() == partEnd) { ok = true; break }
                    throw IOException("$suffix short read (${part.length() - partStart}/$partLen)")
                } catch (e: Failed) {
                    throw e
                } catch (e: IOException) {
                    if (cancelled()) throw Failed("stopped")
                    if (diskFull(app, e)) throw Failed(AppText.get(R.string.job_fetch_disk_full))
                    last = e
                    try { Thread.sleep(2_000L * attempt) } catch (_: InterruptedException) { throw Failed("stopped") }
                } finally {
                    connections.remove(c)
                    c.disconnect()
                }
            }
            if (!ok) {
                throw Failed(AppText.get(R.string.job_fetch_no_server, image.gzName, last?.message ?: "GitHub download failed ($suffix)"))
            }
            partStart = partEnd
        }
    }

    private fun diskFull(app: Context, e: IOException): Boolean =''',
        "ImageFetcher downloadMagicOsParts",
    )


def patch_root_scripts(oneos_root, gsi, set_entries):
    p_root = os.path.join(
        oneos_root,
        "app-android", "app", "src", "full", "assets", "root", "oneos_root.sh",
    )
    files_str = " ".join(sorted(set_entries.keys()))
    replace_once(
        p_root,
        'SET_ORIGINOSEIGHT="',
        f'SET_MAGICOS11="{files_str}"\nSET_ORIGINOSEIGHT="',
        "SET_MAGICOS11",
    )
    replace_once(
        p_root,
        '        *) a17_on_a16_set "$1" "$2" ;;',
        '        *" magicos11-magic7pro") echo magicos11 ;;\n        *) a17_on_a16_set "$1" "$2" ;;',
        "profile_set magicos11",
    )
    replace_once(
        p_root,
        '        helloui17-wukong) echo "17787023360 678135b00a9e708f9e688b1358214d486cad0466dfa094c236669a496e785416" ;;',
        '        helloui17-wukong) echo "17787023360 678135b00a9e708f9e688b1358214d486cad0466dfa094c236669a496e785416" ;;\n'
        f'        magicos11-magic7pro) echo "{int(gsi["RAW_BYTES"])} {gsi["RAW_SHA256"].lower()}" ;;',
        "image_raw magicos11",
    )
    replace_once(
        p_root,
        '        android18) echo "$SET_ANDROIDPREVIEW" ;;',
        '        android18) echo "$SET_ANDROIDPREVIEW" ;;\n        magicos11) echo "$SET_MAGICOS11" ;;',
        "set_files magicos11",
    )
    replace_once(
        p_root,
        "        helloui17) echo helloui17-wukong ;;",
        "        helloui17) echo helloui17-wukong ;;\n        magicos11) echo magicos11-magic7pro ;;",
        "set_image magicos11",
    )
    replace_once(
        p_root,
        "        helloui17-wukong) echo motorola ;;",
        "        helloui17-wukong) echo motorola ;;\n        magicos11-magic7pro) echo magicos ;;",
        "image_family magicos11",
    )
    replace_once(
        p_root,
        '    elif grep -q -s -F "com.motorola." "$pk"; then\n        echo motorola',
        '    elif grep -q -s -F "com.motorola." "$pk"; then\n        echo motorola\n'
        '    elif grep -q -s -F "com.hihonor." "$pk"; then\n        echo magicos',
        "data_family magicos",
    )

    p_stat = os.path.join(
        oneos_root,
        "app-android", "app", "src", "full", "assets", "root", "status.list",
    )
    replace_once(
        p_stat,
        "com.motorola.; do",
        "com.motorola. com.hihonor.; do",
        "status.list com.hihonor.",
    )


def patch_packages_and_gradle(oneos_root, manifest_dir, set_entries):
    pkg_dir = os.path.join(oneos_root, "app-android", "packages")
    shutil.copy2(os.path.join(manifest_dir, "magicos11.sha256"), os.path.join(pkg_dir, "magicos11.sha256"))
    shutil.copy2(os.path.join(manifest_dir, "magicos11.guards.txt"), os.path.join(pkg_dir, "magicos11.guards.txt"))

    # Merge sizes.txt (deduplicating by sha256)
    sizes_path = os.path.join(pkg_dir, "sizes.txt")
    existing_sizes = {}
    with open(sizes_path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    for l in lines:
        s = l.strip()
        if s and not s.startswith("#"):
            parts = s.split()
            if len(parts) == 2:
                existing_sizes[parts[0].lower()] = parts[1]
    new_sizes = parse_sizes(os.path.join(manifest_dir, "magicos11.sizes.txt"))
    added_sz = 0
    for h, sz in sorted(new_sizes.items()):
        if h not in existing_sizes:
            lines.append(f"{h} {sz}")
            existing_sizes[h] = str(sz)
            added_sz += 1
    with open(sizes_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Updated packages/sizes.txt (+{added_sz} entries)")

    # Merge remote.txt (deduplicating by sha256; append our gh source if already listed)
    remote_path = os.path.join(pkg_dir, "remote.txt")
    with open(remote_path, "r", encoding="utf-8") as f:
        rlines = f.read().splitlines()
    existing_remote = {}
    for idx, l in enumerate(rlines):
        s = l.strip()
        if s and not s.startswith("#"):
            parts = s.split(None, 1)
            if len(parts) == 2:
                existing_remote[parts[0].lower()] = (idx, parts[1])
    added_rem = 0
    with open(os.path.join(manifest_dir, "magicos11.remote.txt"), "r", encoding="utf-8") as f:
        for l in f:
            s = l.strip()
            if not s or s.startswith("#"):
                continue
            h, src = s.split(None, 1)
            h = h.lower()
            if h not in existing_remote:
                rlines.append(f"{h} {src}")
                existing_remote[h] = (len(rlines) - 1, src)
                added_rem += 1
            else:
                idx, cur = existing_remote[h]
                if src not in cur.split(","):
                    rlines[idx] = f"{h} {cur},{src}"
    with open(remote_path, "w", encoding="utf-8") as f:
        f.write("\n".join(rlines) + "\n")
    print(f"Updated packages/remote.txt (+{added_rem} entries)")

    # Add magicos11 to series.txt lines
    series_path = os.path.join(pkg_dir, "series.txt")
    with open(series_path, "r", encoding="utf-8") as f:
        slines = f.read().splitlines()
    new_slines = []
    for l in slines:
        if l.strip() and not l.strip().startswith("#") and "magicos11" not in l.split():
            new_slines.append(l + " magicos11")
        else:
            new_slines.append(l)
    with open(series_path, "w", encoding="utf-8") as f:
        f.write("\n".join(new_slines) + "\n")
    print("Updated packages/series.txt")

    # Patch app/build.gradle.kts
    p_gradle = os.path.join(oneos_root, "app-android", "app", "build.gradle.kts")
    replace_once(
        p_gradle,
        '    put("helloui17", File(repoRoot, "out/overlays_helloui17_r5") to listOf("tethering_payload.img"))',
        '    put("helloui17", File(repoRoot, "out/overlays_helloui17_r5") to listOf("tethering_payload.img"))\n'
        '    put("magicos11", File(repoRoot, "out/overlays_magicos11") to listOf("tethering_payload.img"))',
        "packageSets magicos11",
    )
    replace_once(
        p_gradle,
        '        versionName = "0.5.79"',
        '        versionName = "0.5.79-magicos11"',
        "versionName suffix",
    )


def main():
    if len(sys.argv) != 3:
        sys.exit("Usage: patch_app_android_magicos11.py <OneOS checkout dir> <manifests dir>")
    oneos_root, manifest_dir = sys.argv[1], sys.argv[2]
    gsi = parse_kv(os.path.join(manifest_dir, "gsi_hashes.txt"))
    set_entries = parse_sha_list(os.path.join(manifest_dir, "magicos11.sha256"))
    guarded = parse_sha_list(os.path.join(manifest_dir, "magicos11.guards.txt"))
    sizes = parse_sizes(os.path.join(manifest_dir, "magicos11.sizes.txt"))
    has_gms = "gmssystem_payload.img" in set_entries
    print(f"Manifest summary: {len(set_entries)} files, {len(guarded)} guarded, gms_payload={has_gms}")

    patch_images(oneos_root, gsi, has_gms)
    patch_package_sets(oneos_root, set_entries, set(guarded.keys()), sizes)
    patch_profiles(oneos_root)
    patch_artwork_framing(oneos_root)
    patch_stage_status(oneos_root)
    patch_ui(oneos_root)
    patch_root_scripts(oneos_root, gsi, set_entries)
    patch_packages_and_gradle(oneos_root, manifest_dir, set_entries)
    print("All app-android MagicOS 11 patches applied cleanly!")


if __name__ == "__main__":
    main()
