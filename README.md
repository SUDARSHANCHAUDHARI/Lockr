# Lockr

![License](https://img.shields.io/badge/license-MIT-green) ![Python](https://img.shields.io/badge/python-3.8%2B-blue) ![Platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey)

> Explains a lockfile diff in plain English.

Lockr compares two versions of a lockfile and tells you which packages were added, removed, upgraded or downgraded. It flags major version bumps so you know where to read the changelog. A lockfile diff can run to thousands of lines. Lockr turns it into a short list.

## Overview

Give it two files, or one file plus a git revision. Lockr works out the format, reads the packages from both sides, and prints the difference as text or JSON.

## Features

- Reads `package-lock.json` (v1, v2, v3), `pnpm-lock.yaml` (v5, v6, v9), `yarn.lock` (classic and Berry), `Cargo.lock`, `poetry.lock` and `requirements.txt`
- Compares two files, or a file against `git show <rev>:<file>`
- Lists added, removed, upgraded and downgraded packages
- Flags major bumps, and notes 0.x minor bumps that may break
- Flags a package whose source or hash changed at the same version (resolved URL, integrity, checksum) as high risk
- Reports `requirements.txt` option lines (`--index-url`, `-e`, ...) and URL lines as their own entries
- Handles packages that appear in more than one version
- Escapes control, bidi and zero-width characters in lockfile text before printing
- Compares versions as numbers (1.10.0 is newer than 1.9.0) and ranks pre-releases below releases
- Text output by default, `--json` for scripts
- Python standard library only

## Usage

```bash
# two files
python3 lockr.py old/package-lock.json new/package-lock.json

# a file at an older revision against your working copy
python3 lockr.py --rev HEAD~1 package-lock.json

# two revisions, in another repository
python3 lockr.py --repo ~/code/app --rev v1.0.0 --new-rev v1.1.0 Cargo.lock

# JSON output
python3 lockr.py --json requirements.old.txt requirements.txt
```

Example output:

```
old.txt -> new.txt [requirements]: 1 added, 2 upgraded (1 major)

Major upgrades (read the changelog):
  flask 1.1.0 -> 2.0.0  MAJOR

Upgraded:
  requests 2.27.0 -> 2.28.0

Added:
  click 8.0.0
```

The format comes from the file name, or from the content when the name does not help. Force it with `--format npm|pnpm|yarn|cargo|poetry|requirements`.

`python3 lockr.py --version` prints the version. The script is executable, so `./lockr.py ...` works too.

Exit codes: `0` on success (also when nothing changed), `1` on an error such as a missing file, bad JSON or a failed `git show`, `2` for bad arguments, `130` after Ctrl-C. Errors are one line on stderr.

Limits: `requirements.txt` is read for pinned versions and specifiers, not resolved. A 60,000 package `package-lock.json` (7 MB) takes about half a second.

Run the tests:

```bash
python3 -m unittest discover -s tests
```

## Requirements

- Python 3.8 or newer
- Git (only for `--rev`)

## Tech Stack

- Python 3 (standard library only)
- `unittest` for tests

## License

MIT © 2026 Sudarshan Kishor Chaudhari (SudarshanTechLabs) — see [LICENSE](LICENSE).

---

## About

I'm Sudarshan Kishor Chaudhari, a Senior Quality Engineer, Test Automation specialist, and AI systems builder based in Bangkok, Thailand.

I have 13+ years of experience in software quality engineering, working across SaaS, fintech, gaming, web, mobile, cloud, and digital signage platforms. My background combines hands-on test automation with QA leadership, test strategy, CI/CD, release quality, production investigation, and cross-platform validation.

Alongside my professional QA career, I run [SudarshanTechLabs](https://sudarshantechlabs.com/), my independent engineering and product lab where I design, build, test, and ship software across Android, web, AI, cybersecurity, developer tooling, and cross-platform applications.

### What I work on

- ⚙️ **Quality Engineering & Test Automation** — Playwright, Selenium, Cypress, Appium, API testing, automation frameworks, end-to-end testing, CI/CD, release gates, GitHub Actions, risk-based testing, and production validation
- 🤖 **AI Systems & Automation** — AI agents, multi-agent orchestration, MCP servers, AI-assisted QA, prompt tooling, developer workflows, automation systems, and Claude Code plugins
- 📱 **Mobile & Cross-Platform Applications** — Android applications built with Kotlin and Jetpack Compose, Google Play releases, automated build and publishing pipelines, and cross-platform development spanning iOS, web, Windows, and macOS
- 🌐 **Web Applications & Platforms** — Full-stack applications using Next.js, TypeScript, Firebase, Cloudflare, REST APIs, and modern web infrastructure
- 🛠️ **Developer Tooling & CLI Engineering** — Rust, Python, TypeScript, CLI utilities, multi-repository tooling, build automation, release tooling, and engineering productivity systems
- 🛡️ **Cybersecurity & Observability** — Threat detection, log analysis, security auditing, vulnerability assessment, monitoring, and security-focused developer tools
- 📺 **Digital Signage & Device Platforms** — Content validation, playback testing, device compatibility, production investigation, monitoring, and QA across diverse hardware and operating-system environments

My work sits at the intersection of quality engineering, automation, AI, and software development. I approach products with a QA mindset from the beginning: understanding failure modes, designing for testability, automating repetitive work, and building release confidence into the engineering process.

Through SudarshanTechLabs, I also build products and tools from idea to production, covering architecture, development, testing, CI/CD, release automation, monitoring, and ongoing maintenance.

🌐 [sudarshantechlabs.com](https://sudarshantechlabs.com/) · 💼 [LinkedIn](https://linkedin.com/in/sudarshan-chaudhari) · 🐙 [GitHub](https://github.com/SUDARSHANCHAUDHARI) · ✉️ [sunny.sudarshan@gmail.com](mailto:sunny.sudarshan@gmail.com)
