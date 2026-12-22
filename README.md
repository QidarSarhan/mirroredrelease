# MirroredRelease

<p align="center"><img src="docs/banner.svg" alt="MirroredRelease banner"></p>

**Status** · v0.1.0, first public release.

**Check that the copy you're about to publish matches the original.** MirroredRelease compares two local release folders, or a folder and a manifest, and lists the files that differ. It runs on Linux with Python 3.11.

## Quick install

```bash
npx skills add QidarSarhan/mirroredrelease
```

[![skills.sh](https://skills.sh/b/QidarSarhan/mirroredrelease)](https://skills.sh/QidarSarhan/mirroredrelease)

MirroredRelease compares staged release directories or a staged directory and a supplied manifest by path, size, SHA-256 digest and POSIX permission bits.

Run `python3 -I skills/mirroredrelease/scripts/mirroredrelease.py` on Linux with Python 3.11. The runtime needs Linux mount IDs. [CLI and format contract](skills/mirroredrelease/references/input-format.md) · [Limits](skills/mirroredrelease/references/limits.md)

## Quick Start

[العربية](README.ar.md)

Run from the product root on Linux with Python 3.11.

```sh
python3 -I skills/mirroredrelease/scripts/mirroredrelease.py demo --stage match
python3 -I skills/mirroredrelease/scripts/mirroredrelease.py demo --stage drift
```

The match stage reports `IDENTICAL` (exit 0). Drift reports `MISMATCH` (exit 3). With `--output json`, check `status` for the verdict and `mismatches[0].type` for `CONTENT_MISMATCH`. The two copies of `widget.txt` have the same size and different digests. The release owner chooses the reference copy.

After installing the skill, invoke “Use $mirroredrelease to run the match and drift demo.” Compare the statuses and exits with the [expected synthetic transcript](docs/demo/mirroredrelease-output.txt). Time that invocation to measure host latency.

Apache-2.0 licensed.

## Install

Build `dist/mirroredrelease-skill.zip` with `python3 -I tools/build.py --dist`. The archive contains the standalone `mirroredrelease/` skill folder.

Copy the full `skills/mirroredrelease/` directory from the checkout to the matching project location. Each path below ends at the installed skill directory.

| Host | Project location |
| --- | --- |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/mirroredrelease/` |
| [Codex](https://learn.chatgpt.com/docs/build-skills) | `.agents/skills/mirroredrelease/` |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `.gemini/skills/mirroredrelease/` |
| [GitHub Copilot](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/add-skills) | `.github/skills/mirroredrelease/` |
| [Cursor](https://cursor.com/docs/context/skills) | `.cursor/skills/mirroredrelease/` |
| [OpenCode](https://opencode.ai/docs/skills/) | `.opencode/skills/mirroredrelease/` |
| [Claude](https://support.claude.com/en/articles/12512198-how-to-create-custom-skills) | In Customize > Skills, upload a ZIP with `mirroredrelease/` at the archive root and `mirroredrelease/SKILL.md` inside it. |

Ask the host to use mirroredrelease explicitly. Check discovery with a synthetic example before supplying your own inputs. CI covers the terminal workflow and package checks.

The CLI needs a Linux execution environment even when installed in a host.

## Verified

These checks are configured in CI. See the workflow runs for results by commit.

| Check | CI command and scope | Runner and Python |
| --- | --- | --- |
| Unit tests | `python -I -W error -m unittest discover -s tests`. Filesystem-backed parity and manifest cases, plus both synthetic demo stages. | Ubuntu on 3.11 |
| Package check | `python -I tools/build.py --check` | Ubuntu on 3.11 |

[CI workflow runs](https://github.com/QidarSarhan/mirroredrelease/actions/workflows/ci.yml)
