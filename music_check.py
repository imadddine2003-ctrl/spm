import os, sys, shutil, tempfile, subprocess, traceback

q = " ".join(sys.argv[1:]) or "fairuz"
print("python:", sys.version.split()[0])
print("ffmpeg :", shutil.which("ffmpeg") or "(غير موجود في PATH، سيستعمل imageio_ffmpeg)")
for n in ("deno", "node", "bun", "qjs"):
    print(f"{n:7}:", shutil.which(n) or "-")
r = subprocess.run([sys.executable, "-m", "yt_dlp", "--version"], capture_output=True, text=True)
print("yt-dlp :", (r.stdout or r.stderr).strip())
try:
    import yt_dlp_ejs; print("yt-dlp-ejs: موجود")
except Exception:
    print("yt-dlp-ejs: غير موجود  ->  pip install -U \"yt-dlp[default]\"")

from vc_core import download_audio, encode_audio_file, _ytdlp_extra_args
print("extra args:", _ytdlp_extra_args())
tmp = tempfile.mkdtemp(prefix="mc_")
try:
    from music_player import _yt_info_sync
    info = _yt_info_sync(q)
    print("1) بحث     :", "OK" if info else "FAIL", info and info["title"])
    if not info: sys.exit(1)
    raw = download_audio(info["url"], tmp)
    print("2) تحميل   : OK", os.path.basename(raw), os.path.getsize(raw), "bytes")
    ogg = encode_audio_file(raw, tmp, None, 1.0, 20)
    print("3) تحويل   : OK", len(ogg), "bytes")
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "music_samples")
    os.makedirs(out_dir, exist_ok=True)
    for br in (18000, 24000, 32000, 40000):
        data = encode_audio_file(raw, tmp, br, 1.0, 20, 0.0, f"s{br}.opus")
        path = os.path.join(out_dir, f"sample_{br // 1000}k.opus")
        open(path, "wb").write(data)
        print(f"   عينة {br // 1000}kbps ->", path)
    print("\nكل شي يخدم محليا -> المشكلة في الدخول/الصوت (شوف VC_DEBUG=1)")
except Exception as e:
    print("\n❌ فشل:", type(e).__name__, e)
    traceback.print_exc()
finally:
    shutil.rmtree(tmp, ignore_errors=True)
