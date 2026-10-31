import os
import sys
import shutil
import zipfile
import subprocess

JAVA_HOME = os.environ.get("JAVA_HOME", r"C:\Program Files\Eclipse Adoptium\jdk-17.0.20.101-hotspot")
SDK_ROOT = os.environ.get("ANDROID_HOME", r"C:\Android\sdk")
BUILD_TOOLS = os.path.join(SDK_ROOT, "build-tools", "34.0.0") if os.path.exists(SDK_ROOT) else ""
PLATFORM = os.path.join(SDK_ROOT, "platforms", "android-34") if os.path.exists(SDK_ROOT) else ""
ANDROID_JAR = os.path.join(PLATFORM, "android.jar") if PLATFORM else ""

APP_DIR = os.path.dirname(os.path.abspath(__file__))
BUILD_DIR = os.path.join(APP_DIR, "build")
OUTPUT_APK = os.path.join(APP_DIR, "Antigravity_Remote.apk")

def build():
    shutil.rmtree(BUILD_DIR, ignore_errors=True)
    os.makedirs(os.path.join(BUILD_DIR, "gen"), exist_ok=True)
    os.makedirs(os.path.join(BUILD_DIR, "bin"), exist_ok=True)
    os.makedirs(os.path.join(BUILD_DIR, "dex"), exist_ok=True)

    env = os.environ.copy()
    env["JAVA_HOME"] = JAVA_HOME
    env["PATH"] = os.path.join(JAVA_HOME, "bin") + ";" + BUILD_TOOLS + ";" + env["PATH"]

    aapt2 = os.path.join(BUILD_TOOLS, "aapt2.exe")
    zipalign = os.path.join(BUILD_TOOLS, "zipalign.exe")
    apksigner = os.path.join(BUILD_TOOLS, "apksigner.bat")
    d8 = os.path.join(BUILD_TOOLS, "d8.bat")
    javac = os.path.join(JAVA_HOME, "bin", "javac.exe")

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
    print("7. Signing APK...")
    keystore = os.path.join(APP_DIR, "app.keystore")
    subprocess.check_call([
        apksigner, "sign",
        "--ks", keystore,
        "--ks-pass", "pass:antigravity",
        "--out", OUTPUT_APK,
        aligned_apk
    ], env=env)

    print(f"[SUCCESS] APK built at: {OUTPUT_APK} (Size: {os.path.getsize(OUTPUT_APK)/1024:.2f} KB)")

if __name__ == "__main__":
    build()
