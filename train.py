"""
Train Lumi from scratch.   Usage:  python train.py  [--iters 4000]

The model starts out as random numbers, so it can't do anything yet.
At every step it sees a piece of conversation, predicts the next character,
and nudges its weights a tiny bit so the error ('loss') gets smaller.
After thousands of steps it can give answers.
"""
import argparse
import hashlib
import time
import torch

from model import MiniGPT, Tokenizer

p = argparse.ArgumentParser()
p.add_argument("--iters", type=int, default=4000)
p.add_argument("--convs", type=int, default=60000, help="number of training conversations")
p.add_argument("--batch", type=int, default=64)
p.add_argument("--block", type=int, default=256, help="how many characters the model can look back")
p.add_argument("--dim", type=int, default=384)
p.add_argument("--layers", type=int, default=6)
p.add_argument("--heads", type=int, default=6)
p.add_argument("--lr", type=float, default=1e-3)
p.add_argument("--out", default="lumi.pt")
p.add_argument("--corpus", default=None, help="plain text file to learn the language from")
p.add_argument("--mix", type=float, default=0.5, help="share of each batch taken from the corpus")
p.add_argument("--init", default=None,
               help="fine-tune: continue from this model instead of from scratch")
args = p.parse_args()

init = None
if args.init:
    init = torch.load(args.init, map_location="cpu", weights_only=True)
    c = init["config"]  # copy the architecture of the existing model
    args.block, args.dim, args.layers, args.heads = c["block_size"], c["dim"], c["layers"], c["heads"]
    print(f"Fine-tuning from {args.init}")

device = "cuda" if torch.cuda.is_available() else "cpu"
torch.manual_seed(1337)

# --- data --------------------------------------------------------------------
from data import build_stream
print("Generating conversations...")
train_text, train_mask = build_stream(args.convs, seed=0)
val_text, val_mask = build_stream(2000, seed=999)  # new conversations for testing
extra = "?!.,:;'\"-+()0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ "
if init:
    tok = Tokenizer(init["chars"])  # same characters as the old model, or it won't fit
    missing = set(train_text) - set(tok.chars)
    if missing:
        raise SystemExit(f"New characters in the data that the old model doesn't know: {sorted(missing)}. "
                         "Remove them from data.py or train from scratch.")
else:
    corpus_chars = ""
    if args.corpus:
        with open(args.corpus, encoding="utf-8") as f:
            corpus_chars = "".join(sorted(set(f.read())))
    tok = Tokenizer(train_text + val_text + extra + corpus_chars)
print(f"{len(train_text):,} characters of training data, vocabulary of {len(tok)} characters")

def to_tensors(text, mask):
    return torch.tensor(tok.encode(text), dtype=torch.long), torch.tensor(mask, dtype=torch.bool)

train_ids, train_m = to_tensors(train_text, train_mask)
val_ids, val_m = to_tensors(val_text, val_mask)

corpus_ids = corpus_val = None
if args.corpus:  # fast encoding with numpy: a Python list of 60 million characters uses too much memory
    import numpy as np
    with open(args.corpus, encoding="utf-8") as f:
        ctext = f.read()
    codes = np.frombuffer(ctext.encode("utf-32-le"), dtype=np.uint32)
    lut = np.full(int(codes.max()) + 1, tok.unk, dtype=np.int16)
    for ch, i in tok.stoi.items():
        if ord(ch) < len(lut):
            lut[ord(ch)] = i
    allc = torch.from_numpy(lut[codes].copy())
    cut = int(len(allc) * 0.995)
    corpus_ids, corpus_val = allc[:cut], allc[cut:]
    print(f"Corpus: {len(ctext):,} characters of real text, {args.mix:.0%} of each batch")
    del ctext, codes

def get_batch(ids, m, n=None):
    n = args.batch if n is None else n
    ix = torch.randint(len(ids) - args.block - 1, (n,))
    x = torch.stack([ids[i:i + args.block] for i in ix]).long()
    y = torch.stack([ids[i + 1:i + 1 + args.block] for i in ix]).long()
    ym = torch.stack([m[i + 1:i + 1 + args.block] for i in ix]) if m is not None else torch.ones_like(y, dtype=torch.bool)
    return x, y, ym

def mixed_batch(ids, m, cids):
    """Part conversations (learning on Lumi's turns) and part plain text (learning on everything)."""
    nc = int(round(args.batch * args.mix)) if cids is not None else 0
    parts = [get_batch(ids, m, args.batch - nc)]
    if nc:
        parts.append(get_batch(cids, None, nc))
    return tuple(torch.cat(t).to(device) for t in zip(*parts))

# --- model -------------------------------------------------------------------
model = MiniGPT(len(tok), args.block, args.dim, args.layers, args.heads).to(device)
if init:
    model.load_state_dict(init["model"])
print(f"Model: {model.num_params() / 1e6:.1f} million parameters, on {device}")
opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.1, betas=(0.9, 0.95))

def lr_at(step):  # warm up gently first, then slowly decay (cosine)
    warm = 200
    if step < warm:
        return args.lr * step / warm
    prog = (step - warm) / max(1, args.iters - warm)
    return args.lr * (0.1 + 0.9 * 0.5 * (1 + torch.cos(torch.tensor(prog * 3.14159)).item()))

@torch.no_grad()
def val_loss():
    model.eval()
    losses = []
    for _ in range(20):
        x, y, m = (t.to(device) for t in get_batch(val_ids, val_m))
        with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
            losses.append(model(x, y, m)[1].item())
    model.train()
    return sum(losses) / len(losses)

@torch.no_grad()
def corpus_loss():
    if corpus_val is None:
        return float("nan")
    model.eval()
    losses = []
    for _ in range(10):
        x, y, m = (t.to(device) for t in get_batch(corpus_val, None))
        with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
            losses.append(model(x, y, m)[1].item())
    model.train()
    return sum(losses) / len(losses)

def save():
    torch.save({"model": model.state_dict(), "config": model.config, "chars": tok.chars, "lang": "en"}, args.out)
    # fingerprint of the model: the app refuses a file that was changed afterwards
    with open(args.out, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    with open(args.out + ".sha256", "w") as f:
        f.write(digest)

# --- training-----------------------------------------------------------------
t0 = time.time()
for step in range(1, args.iters + 1):
    for g in opt.param_groups:
        g["lr"] = lr_at(step)
    x, y, m = mixed_batch(train_ids, train_m, corpus_ids)
    with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
        _, loss = model(x, y, m)
    opt.zero_grad(set_to_none=True)
    loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    opt.step()
    if step % 250 == 0 or step == 1:
        print(f"step {step:5d}/{args.iters} | loss {loss.item():.3f} | "
              f"val {val_loss():.3f} | text {corpus_loss():.3f} | {time.time() - t0:.0f}s", flush=True)
    if step % 1000 == 0:
        save()

save()
print(f"Done! Model saved to {args.out}. Start chatting with: python chat.py")
