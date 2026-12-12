# Security policy

## Supported versions

Lumi is a small hobby project. Only the latest version on the `main` branch gets fixes.

| Version | Supported |
|---|---|
| `main` (latest) | yes |
| Older commits | no |
| `lumi-free-en.pt` (experimental release) | yes, the model file and its loading |

## Reporting a vulnerability

Please **don't** open a public issue for a security problem.

Report it privately instead:
[**Report a vulnerability**](https://github.com/knoxvdk-netizen/LUMI-AI-Chat-Bot/security/advisories/new)
(Security tab → Advisories → *Report a vulnerability*).

Please include:
- what the problem is and what someone could do with it
- the steps to reproduce it (a file, a message or a request)
- your Python, PyTorch and Windows/macOS/Linux versions

What you can expect:
- a first answer within **7 days**
- a fix or a clear explanation within **30 days**
- credit in the fix, if you want it

## What counts as a security problem

Lumi runs fully offline, so the interesting parts are:

- **Model files:** a `.pt` file that runs code when it is loaded, or that gets past the SHA-256 check
- **Uploaded files:** a text file or image that crashes Lumi, uses huge amounts of memory, or gets run or copied
- **Web mode (`chat.py --web`):** another website or program on your computer talking to Lumi, or getting script into the page (XSS)
- **The desktop app:** anything that makes it open a network port or read files you didn't pick

Not a security problem: Lumi giving a wrong or silly answer. It's a 14M-parameter model, so that happens!
Please open a normal issue for that.

## How Lumi already protects you

See the [Security section in the README](README.md#security): models are loaded with
`weights_only=True` and checked against a SHA-256 fingerprint, the app opens no network port,
web mode only listens on `127.0.0.1` with a secret token and a strict CSP, and uploaded files
are only read, never run.
