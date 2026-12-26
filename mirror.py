import hashlib, urllib.request
SHA = "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a"
for u in ("https://huggingface.co/tomjackson2023/rembg/resolve/main/isnet-general-use.onnx", "https://huggingface.co/fofr/comfyui/resolve/main/rembg/isnet-general-use.onnx", "https://huggingface.co/martintomov/comfy/resolve/main/rembg/isnet-general-use.onnx", "https://huggingface.co/xuebinqin/DIS/resolve/main/isnet-general-use.onnx", "https://huggingface.co/skytnt/isnet-general-use/resolve/main/isnet-general-use.onnx", "https://huggingface.co/Xenova/isnet-general-use/resolve/main/onnx/model.onnx"):
    try: b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=120).read(); print("ЗЕРКАЛО", hashlib.sha256(b).hexdigest() == SHA, len(b), u, flush=True)
    except Exception as e: print("ЗЕРКАЛО нет", str(e)[:80], u, flush=True)
