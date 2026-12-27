"""Wan2.2 TI2V-5B (3단계 증류판 FastWan) CPU 실행기. 단계마다 모델을 하나만 올려 메모리 15GB 로 돈다.
  wan.py text  jobs.json          프롬프트 → 임베딩
  wan.py image jobs.json          밑그림/시작 이미지 → 잠재값
  wan.py gen   jobs.json          잠재 영상 생성
  wan.py dec   jobs.json          mp4 로 복원 (가장 느림: 576x1024 에서 1초(24장)에 5분쯤)
  wan.py cut   <mp4> <폴더> <초>  30fps 로 늘려 0001.jpg... 저장 (reels/film.py 가 읽는다)
jobs: [{"id","prompt","w","h","frames"(4n+1),"seed","steps":[900,757,522],
        "guide": 밑그림 png, "mask": 흰 곳만 새로 그림}]
steps 첫 값이 클수록 밑그림에서 멀어진다 (1000=무시, 900=구도만, 757=거의 그대로).
WAN_HOME(기본 ~/wan)/models/fastwan 에 모델, WAN_HOME/work 에 결과.
"""
import gc, json, os, sys, time
from pathlib import Path
import numpy as np, torch
from PIL import Image
ROOT = Path(os.environ.get("WAN_HOME", Path.home() / "wan")); W = ROOT / "work"; M = Path(os.environ.get("WAN_MODEL", ROOT / "models/fastwan"))
torch.set_num_threads(int(os.environ.get("THREADS", "4"))); torch.set_grad_enabled(False); BF = torch.bfloat16
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)

def text(jobs):
    from transformers import AutoTokenizer, UMT5EncoderModel
    todo = [j for j in jobs if not (W / f"{j['id']}.txt.pt").exists() or torch.load(W / f"{j['id']}.txt.pt")["prompt"] != j["prompt"]]
    if not todo: return
    tok = AutoTokenizer.from_pretrained(M / "tokenizer"); t = time.time()
    enc = UMT5EncoderModel.from_pretrained(M / "text_encoder", dtype=BF, low_cpu_mem_usage=True).eval(); log("text encoder", round(time.time() - t), "s")
    for j in todo:
        x = tok([j["prompt"]], padding="max_length", max_length=512, truncation=True, add_special_tokens=True, return_attention_mask=True, return_tensors="pt")
        n = int(x.attention_mask.sum()); e = enc(x.input_ids, x.attention_mask).last_hidden_state[0]
        e[n:] = 0
        torch.save({"prompt": j["prompt"], "emb": e.to(BF)}, W / f"{j['id']}.txt.pt"); log("text", j["id"], n, "tokens")

def vae():
    from diffusers import AutoencoderKLWan
    v = AutoencoderKLWan.from_pretrained(M / "vae", torch_dtype=BF).eval()
    for m in v.modules():
        if isinstance(m, torch.nn.Conv3d): m.weight.data = m.weight.data.contiguous(memory_format=torch.channels_last_3d)
    return v

def stats(v):
    return (torch.tensor(v.config.latents_mean).view(1, -1, 1, 1, 1), torch.tensor(v.config.latents_std).view(1, -1, 1, 1, 1))

def image(jobs):
    todo = [j for j in jobs if j.get("image")]
    gd = [j for j in jobs if j.get("guide")]
    if not todo and not gd: return
    v = vae(); m, s = stats(v)
    for j in gd:                                                        # 밑그림(정지 화면)을 영상 길이만큼 늘려 인코딩
        t = time.time(); im = Image.open(j["guide"]).convert("RGB").resize((j["w"], j["h"]), Image.LANCZOS)
        x = (torch.from_numpy(np.asarray(im).copy()).float().permute(2, 0, 1)[None, :, None] / 127.5 - 1).expand(-1, -1, min(j["frames"], 9), -1, -1)
        z = (v.encode(x.to(BF)).latent_dist.mode().float() - m) / s
        F = (j["frames"] - 1) // 4 + 1
        if F > z.shape[2]: z = torch.cat([z, z[:, :, -1:].expand(-1, -1, F - z.shape[2], -1, -1)], 2)
        torch.save(z, W / f"{j['id']}.guide.pt"); log("guide", j["id"], tuple(z.shape), round(time.time() - t, 1), "s")
    for j in todo:
        im = Image.open(j["image"]).convert("RGB").resize((j["w"], j["h"]), Image.LANCZOS)
        x = torch.from_numpy(np.asarray(im).copy()).float().permute(2, 0, 1)[None, :, None] / 127.5 - 1
        z = v.encode(x.to(BF)).latent_dist.mode().float()
        torch.save((z - m) / s, W / f"{j['id']}.img.pt"); log("image", j["id"], tuple(z.shape))

def gen(jobs):
    from diffusers import WanTransformer3DModel
    t = time.time(); net = WanTransformer3DModel.from_pretrained(M / "transformer", torch_dtype=BF, low_cpu_mem_usage=True).eval()
    log("transformer", round(time.time() - t), "s", net.config.in_channels, net.config.num_layers)
    for j in jobs:
        out = W / f"{j['id']}.lat.pt"
        if out.exists(): log("skip", j["id"]); continue
        F, H, B = (j["frames"] - 1) // 4 + 1, j["h"] // 16, j["w"] // 16
        g = torch.Generator().manual_seed(j.get("seed", 1024))
        emb = torch.load(W / f"{j['id']}.txt.pt")["emb"][None]
        cond = torch.load(W / f"{j['id']}.img.pt") if j.get("image") else None
        mask = torch.ones(1, 1, F, H, B)
        if cond is not None: mask[:, :, 0] = 0
        x = torch.randn(1, 48, F, H, B, generator=g); steps = j.get("steps", [1000, 757, 522])
        keep = base = None
        if j.get("mask"):                                                   # 흰 곳만 새로 그린다
            mk = np.asarray(Image.open(j["mask"]).convert("L").resize((B, H), Image.BILINEAR), np.float32) / 255
            keep, base = torch.from_numpy(mk)[None, None, None], torch.load(W / f"{j['id']}.guide.pt")
        if j.get("guide"): x = (1 - steps[0] / 1000) * torch.load(W / f"{j['id']}.guide.pt") + steps[0] / 1000 * x
        for i, ts in enumerate(steps):
            t = time.time()
            if cond is not None: x = (1 - mask) * cond + mask * x
            tt = (mask[0, 0, :, ::2, ::2] * ts).flatten()[None]
            vel = net(hidden_states=x.to(BF), timestep=tt, encoder_hidden_states=emb, return_dict=False)[0].float()
            x0 = x - ts / 1000 * vel
            if keep is not None: x0 = keep * x0 + (1 - keep) * base         # 마스크 밖은 원본 그대로
            if i + 1 < len(steps):
                sg = steps[i + 1] / 1000; x = (1 - sg) * x0 + sg * torch.randn(x.shape, generator=g)
            else: x = x0
            log("gen", j["id"], f"step {i+1}/{len(steps)}", tt.shape[1], "tokens", round(time.time() - t, 1), "s")
        if cond is not None: x = (1 - mask) * cond + mask * x
        torch.save(x, out)

def dec(jobs):
    import subprocess
    v = vae(); m, s = stats(v)
    for j in jobs:
        out = W / f"{j['id']}.mp4"
        t = time.time(); z = torch.load(W / f"{j['id']}.lat.pt") * s + m
        y = v.decode(z.to(BF), return_dict=False)[0][0].float().clamp(-1, 1)
        fr = ((y + 1) * 127.5).round().byte().permute(1, 2, 3, 0).contiguous().numpy()
        p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{fr.shape[2]}x{fr.shape[1]}", "-r", "24", "-i", "-", "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
        p.communicate(fr.tobytes()); log("dec", j["id"], fr.shape, round(time.time() - t, 1), "s"); del y, fr; gc.collect()

def cut(src, out, seconds):
    """생성한 컷을 필요한 길이로 천천히 늘리고 30fps 로 보간한다. 첫 2장은 색이 튀어서 버린다."""
    import subprocess
    n = int(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries", "stream=nb_read_frames",
                            "-of", "csv=p=0", src], capture_output=True, text=True, check=True).stdout.strip().strip(","))
    k = float(seconds) / ((n - 3) / 24)
    Path(out).mkdir(parents=True, exist_ok=True)
    for f in Path(out).glob("*.jpg"): f.unlink()
    vf = (f"select='gte(n,2)',setpts=(N/24/TB)*{k:.5f},minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:vsbmc=1,"
          "tpad=stop_mode=clone:stop=12,scale=1080:1920:flags=lanczos,eq=saturation=0.92")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vf", vf, "-frames:v", str(int(float(seconds) * 30) + 1), "-q:v", "2",
                    f"{out}/%04d.jpg"], check=True)
    log("cut", src, n, "→", len(list(Path(out).glob("*.jpg"))), f"x{k:.2f}")

if __name__ == "__main__":
    if sys.argv[1] == "cut": cut(*sys.argv[2:5]); sys.exit()
    jobs = json.loads(Path(sys.argv[2]).read_text())
    if len(sys.argv) > 3: jobs = [j for j in jobs if j["id"] in sys.argv[3].split(",")]
    {"text": text, "image": image, "gen": gen, "dec": dec}[sys.argv[1]](jobs)
