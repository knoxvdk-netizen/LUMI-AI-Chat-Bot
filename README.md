<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo-light.svg" alt="Lumi" width="360">
  </picture>
</p>

# Lumi — a mini-AI, trained from scratch

Lumi is a small chatbot: a transformer (the same design as GPT, but with 14.4 million
parameters instead of hundreds of billions), written from scratch in PyTorch and trained
on a single laptop GPU. It runs **fully offline** in its own desktop app.

This repo is meant as a **starting point for your own AI**: change the training data,
train again, and you have your own model with its own personality.

## Quick start
```
pip install -r requirements.txt
pythonw lumi_app.pyw    # the desktop app (or double-click the file)
python chat.py          # chat in the terminal
python chat.py --web    # chat in the browser: http://localhost:8000
python test_lumi.py     # test how good the model is
```
The trained model `lumi.pt` is included, so you don't have to train first.
An NVIDIA GPU is nice, but Lumi also works on the CPU.

## What Lumi can do
- Math (plus and minus up to 50, times tables up to 12) and comparing numbers up to 100
- Capitals, animals, colors, ~65 English → Dutch words, opposites, days and months
- Spell any word, even made-up ones
- Facts, jokes, 41 riddles and a riddle game where it judges your answer
- Remember your name within a chat (512 characters of memory through attention)
- **Look at files**: text files (count words, search, first sentence…) and
  images (size, colors, light/dark, portrait/landscape)
- Tell the time and date
- Refuse harmful requests and say honestly what it doesn't know
- A fixed personality (favorite color: yellow!)

## How it works
| File | What it does |
|---|---|
| `data.py` | Generates ~120,000 practice conversations from templates, with typos and variation |
| `model.py` | The transformer: tokenizer (per character), attention, blocks, generating text |
| `train.py` | Trains the model and writes `lumi.pt` + a SHA-256 fingerprint |
| `chat.py` | The 'brain' around the model: sampling, tools, riddle judge, terminal and web chat |
| `files.py` | Examines uploaded files safely with plain code |
| `lumi_app.pyw` | The desktop app (Tkinter): chats, search, files, pixel-art icons |
| `pixelart.py` | The pixel-art icons, drawn as small grids |
| `logo.py` | Draws the logo: the U of LUMI is the screw base of a light bulb (writes `assets/`) |
| `test_lumi.py` | Test set: math, names, topics, safety, riddles, files |

**Tools.** The model is too small to know the time or really read files. So it writes
tags like `{time}`, `{words}` or `{find:dragon}`, and `chat.py` fills in the real value.
Big AIs use tools the same way.

**Riddle judge.** In the riddle game, plain code checks whether your answer is right
and gives the model the start of its answer ("Good job!" or "Sorry, that's not it.").

## Make your own AI
1. Edit `data.py`:
   - **New topic:** add a group to `INTENTS` with questions and answers.
     Give every kind of question its own group, or the answers get mixed up.
   - **New skill:** write a generator like `turn_capital()` and add it to `GENERATORS`.
   - **Different personality:** change `BOT` and the answers in `INTENTS`.
2. Train:
   - **From scratch** (≈2 hours on an RTX 4050):
     `python train.py --block 512 --batch 32 --layers 8 --heads 6 --dim 384 --iters 8000 --convs 120000`
   - **Continue from Lumi** (≈30 minutes), as long as you add no new characters:
     `python train.py --init lumi.pt --batch 32 --iters 3000 --lr 3e-4 --convs 120000 --out my_ai.pt`
3. Test: `python test_lumi.py my_ai.pt`, then copy it to `lumi.pt` (together with the `.sha256` file).

## Experiment: free-talking Lumi (Dutch, download)
Besides the normal Lumi there is an **experimental model that talks freely**. It was trained
on the same conversations *plus* a part of the Dutch Wikipedia, so it speaks **Dutch**.

| | `lumi.pt` (normal) | `lumi-free-nl.pt` (experiment) |
|---|---|---|
| Language | English | Dutch |
| Size | 14.4M parameters | 31.8M parameters |
| Talks about anything | no, only what it learned | yes, but often nonsense |
| Math | 150/150 | 112/150 |

It learned what Dutch *sounds* like, but not what it is talking about
("De katten is een katten in de Franse stad Manilla…"). That's the honest result of
training a small model on one laptop: free talking needs far more parameters and text.

**Try it:** download `lumi-free-nl.pt` and `lumi-free-nl.pt.sha256` from
[Releases](https://github.com/knoxvdk-netizen/LUMI-AI/releases), put them next to `chat.py` and run
`python chat.py --model lumi-free-nl.pt`. It's 121 MB, too big to keep in the repo itself.

To train one yourself: `train.py --corpus my_text.txt --mix 0.5` mixes plain text into the training.

## Security
| Risk | What Lumi does |
|---|---|
| A tampered model file that runs code (pickle) | Loaded with `weights_only=True`: only numbers, no code |
| Someone changes `lumi.pt` | The SHA-256 fingerprint is checked at every start |
| Other programs talking to Lumi | The desktop app opens **no network port**; web mode only listens on 127.0.0.1 |
| A malicious website sending requests to localhost | Secret token per start, Origin and Host checks, JSON only |
| XSS / clickjacking | Text as `textContent`, strict CSP with nonce, `X-Frame-Options: DENY` |
| Huge or weird input | Max 500 characters, Unicode normalized, body max 4 KB, rate limit |
| Malicious files | Only known extensions, size limits, images verified, nothing is run or copied |

## To be fair
Lumi only knows what's in its training data. Big chatbots learn from trillions of
words on thousands of GPUs; the principle (predicting the next character with a
transformer) is exactly the same.

## License
MIT. See [LICENSE](LICENSE).

Made by [Knox](https://github.com/knoxvdk-netizen).
