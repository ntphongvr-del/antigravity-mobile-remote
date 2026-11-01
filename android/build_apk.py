import os
import sys
import shutil
import zipfile
import subprocess

JAVA_HOME = os.environ.get("JAVA_HOME")
SDK_ROOT = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BUILD_DIR = os.path.join(APP_DIR, "build")
OUTPUT_APK = os.path.join(APP_DIR, "Antigravity_Remote.apk")

def build():
    if not JAVA_HOME or not os.path.exists(JAVA_HOME):
        print("[ERROR] JAVA_HOME environment variable is not set or directory does not exist.", file=sys.stderr)
        print("Please set JAVA_HOME before running build_apk.py (e.g. export JAVA_HOME=/path/to/jdk).", file=sys.stderr)
        sys.exit(1)

    if not SDK_ROOT or not os.path.exists(SDK_ROOT):
        print("[ERROR] ANDROID_HOME environment variable is not set or directory does not exist.", file=sys.stderr)
        print("Please set ANDROID_HOME before running build_apk.py (e.g. export ANDROID_HOME=/path/to/android-sdk).", file=sys.stderr)
        sys.exit(1)

    build_tools_root = os.path.join(SDK_ROOT, "build-tools")
    build_tool_versions = sorted(os.listdir(build_tools_root)) if os.path.exists(build_tools_root) else []
    if not build_tool_versions:
        print("[ERROR] No build-tools found in ANDROID_HOME.", file=sys.stderr)
        sys.exit(1)
    BUILD_TOOLS = os.path.join(build_tools_root, build_tool_versions[-1])

    platforms_root = os.path.join(SDK_ROOT, "platforms")
    platform_versions = sorted(os.listdir(platforms_root)) if os.path.exists(platforms_root) else []
    if not platform_versions:
        print("[ERROR] No platforms found in ANDROID_HOME.", file=sys.stderr)
        sys.exit(1)
    PLATFORM = os.path.join(platforms_root, platform_versions[-1])
    ANDROID_JAR = os.path.join(PLATFORM, "android.jar")

    no_sign = "--no-sign" in sys.argv or os.environ.get("AMR_NO_SIGN") == "1"
    ks_pass = os.environ.get("AMR_KEYSTORE_PASSWORD")
    if not no_sign and not ks_pass:
        print("[ERROR] AMR_KEYSTORE_PASSWORD environment variable is not set.", file=sys.stderr)
        print("Please set AMR_KEYSTORE_PASSWORD before building the APK (or pass --no-sign to compile only).", file=sys.stderr)
        sys.exit(1)

    shutil.rmtree(BUILD_DIR, ignore_errors=True)
    os.makedirs(os.path.join(BUILD_DIR, "gen"), exist_ok=True)
    os.makedirs(os.path.join(BUILD_DIR, "bin"), exist_ok=True)
    os.makedirs(os.path.join(BUILD_DIR, "dex"), exist_ok=True)

    env = os.environ.copy()
    env["JAVA_HOME"] = JAVA_HOME
    env["PATH"] = os.path.join(JAVA_HOME, "bin") + os.pathsep + BUILD_TOOLS + os.pathsep + env["PATH"]

    aapt2 = os.path.join(BUILD_TOOLS, "aapt2.exe" if os.name == "nt" else "aapt2")
    zipalign = os.path.join(BUILD_TOOLS, "zipalign.exe" if os.name == "nt" else "zipalign")
    apksigner = os.path.join(BUILD_TOOLS, "apksigner.bat" if os.name == "nt" else "apksigner")
    d8 = os.path.join(BUILD_TOOLS, "d8.bat" if os.name == "nt" else "d8")
    javac = os.path.join(JAVA_HOME, "bin", "javac.exe" if os.name == "nt" else "javac")

    # 1. Compile resources
    print("1. Compiling resources...")
    res_dir = os.path.join(APP_DIR, "res")
    res_zip = os.path.join(BUILD_DIR, "res.zip")
    subprocess.check_call([aapt2, "compile", "--dir", res_dir, "-o", res_zip], env=env)

    # 2. Link resources and generate R.java
    print("2. Linking resources and generating R.java...")
    manifest = os.path.join(APP_DIR, "AndroidManifest.xml")
    base_apk = os.path.join(BUILD_DIR, "base.apk")
    gen_dir = os.path.join(BUILD_DIR, "gen")
    subprocess.check_call([aapt2, "link", "-I", ANDROID_JAR, "--manifest", manifest, "-o", base_apk, "--java", gen_dir, res_zip, "--auto-add-overlay"], env=env)

    # 3. Compile Java sources
    print("3. Compiling Java sources...")
    java_files = []
    for root, _, files in os.walk(os.path.join(APP_DIR, "src")):
        for f in files:
            if f.endswith(".java"):
                java_files.append(os.path.join(root, f))
    for root, _, files in os.walk(gen_dir):
        for f in files:
            if f.endswith(".java"):
                java_files.append(os.path.join(root, f))

    bin_dir = os.path.join(BUILD_DIR, "bin")
    subprocess.check_call([javac, "-encoding", "UTF-8", "-cp", ANDROID_JAR, "-d", bin_dir] + java_files, env=env)

    # 4. Generate classes.dex with d8
    print("4. Generating classes.dex with d8...")
    class_files = []
    for root, _, files in os.walk(bin_dir):
        for f in files:
            if f.endswith(".class"):
                class_files.append(os.path.join(root, f))
    dex_dir = os.path.join(BUILD_DIR, "dex")
    subprocess.check_call([d8, "--lib", ANDROID_JAR, "--output", dex_dir] + class_files, env=env)

    # 5. Add classes.dex to base.apk
    print("5. Packaging DEX into APK...")
    apk_with_dex = os.path.join(BUILD_DIR, "apk_with_dex.apk")
    shutil.copyfile(base_apk, apk_with_dex)
    dex_file = os.path.join(dex_dir, "classes.dex")
    with zipfile.ZipFile(apk_with_dex, "a", zipfile.ZIP_DEFLATED) as z:
        z.write(dex_file, "classes.dex")

    # 6. Align APK
    print("6. Aligning APK...")
    aligned_apk = os.path.join(BUILD_DIR, "aligned.apk")
    subprocess.check_call([zipalign, "-p", "-f", "-v", "4", apk_with_dex, aligned_apk], env=env, stdout=subprocess.DEVNULL)

    # 7. Sign APK
    if no_sign:
        print("[SUCCESS] Java sources and APK resources compiled and packaged successfully (signing skipped).")
        return

    print("7. Signing APK...")
    keystore = os.environ.get("AMR_KEYSTORE_PATH", os.path.expanduser(r"~/.antigravity_mobile/release.keystore"))

    if not os.path.exists(keystore):
        os.makedirs(os.path.dirname(keystore), exist_ok=True)
        keytool = os.path.join(JAVA_HOME, "bin", "keytool.exe" if os.name == "nt" else "keytool")
        print("Generating new release key (out of repo)...")
        subprocess.check_call([
            keytool, "-genkeypair",
            "-keystore", keystore,
            "-alias", "antigravity_release",
            "-keyalg", "RSA",
            "-keysize", "2048",
            "-validity", "10000",
            "-storepass", ks_pass,
            "-keypass", ks_pass,
            "-dname", "CN=Antigravity, OU=Mobile, O=Remote, L=Local, S=State, C=US"
        ], env=env)

    subprocess.check_call([
        apksigner, "sign",
        "--ks", keystore,
        "--ks-pass", f"pass:{ks_pass}",
        "--out", OUTPUT_APK,
        aligned_apk
    ], env=env)

    print(f"[SUCCESS] APK built at: {OUTPUT_APK} (Size: {os.path.getsize(OUTPUT_APK)/1024:.2f} KB)")

if __name__ == "__main__":
    build()
