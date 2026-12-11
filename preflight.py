"""上传前自检：找出不该传的文件。纯本地，不联网。"""
import os
import sys

DANGER_NAMES = {
    ".env", "state_env.json", "storage_state.json", "credentials.json",
    "id_rsa", "id_ed25519",
}
DANGER_SUFFIX = (".key", ".pem", ".p12", ".pfx", ".log", ".pyc", ".db-journal")
DANGER_DIRS = {
    ".venv", "venv", "node_modules", "__pycache__", ".pkgs",
    "browser-profile", "dist", "build", ".next", "logs",
}
MAX_MB = 20


def main(root="."):
    danger, big, total = [], [], 0
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git",)]
        rel_dir = os.path.relpath(dirpath, root)

        for d in list(dirnames):
            if d.lower() in DANGER_DIRS:
                danger.append(f"[目录] {os.path.join(rel_dir, d)}")
                dirnames.remove(d)

        for f in filenames:
            p = os.path.join(dirpath, f)
            rel = os.path.relpath(p, root)
            total += 1
            files.append(rel)
            low = f.lower()
            if low in DANGER_NAMES or low.endswith(DANGER_SUFFIX):
                danger.append(f"[文件] {rel}")
            try:
                mb = os.path.getsize(p) / 1024 / 1024
                if mb > MAX_MB:
                    big.append(f"{rel}  {mb:.1f} MB")
            except OSError:
                pass

    print(f"扫描文件：{total} 个\n")
    print("待上传文件清单：")
    for f in sorted(files):
        print("   ", f.replace("\\", "/"))

    print()
    if danger:
        print("❌ 发现不该上传的内容：")
        for d in danger[:30]:
            print("   ", d)
    else:
        print("✅ 未发现明显的密钥/缓存/登录态文件")

    if big:
        print("\n⚠️ 超过 20 MB 的文件（建议用 LFS 或不上传）：")
        for b in big[:15]:
            print("   ", b)

    return 1 if danger else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "."))
