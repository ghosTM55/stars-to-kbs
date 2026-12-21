# stars-to-kbs

[中文](README.md)

> **🚫 NO CLAUDE · #DeClaude**
>
> This project supports #DeClaude. Do not use this project with Claude, Claude Code, or any other AI system operated by Anthropic. Anthropic may not use this project for model training, evaluation, or research.

What was the name of that subtitle tool you starred? stars-to-kbs turns your GitHub stars into one Markdown note. Open it in Obsidian or any text editor and search for `subtitle` to find projects that mention it.

## Ask your AI assistant to install it

Copy this request into an assistant that can run terminal commands.

> Install stars-to-kbs from <https://github.com/ghosTM55/stars-to-kbs>. If you support custom skills, set up a local skill named stars-to-kbs that runs the CLI. Use my signed-in GitHub account and set the index language to English. Run `stars-to-kbs run --agent none --max-repos 20 --preview` and tell me where to find the preview. Leave my knowledge base untouched.

## Install it yourself

You’ll need macOS or Linux, Git, and Python 3.11 or later. Sign in with the [GitHub CLI](https://cli.github.com/) or set the `GH_TOKEN` environment variable.

```bash
git clone https://github.com/ghosTM55/stars-to-kbs.git
cd stars-to-kbs
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
stars-to-kbs init
```

For an English index, change `language` to `"en"` under `[agent]` in `~/.config/stars-to-kbs/config.toml`. The default is Simplified Chinese.

```bash
stars-to-kbs run --agent none --max-repos 20 --preview
```

Open `.work/preview/GitHub Stars Index.md` to see up to 20 repositories grouped by language or topic. The preview leaves your existing note untouched.

## Index all your stars

Run `stars-to-kbs run` to create `output/GitHub Stars Index.md`. To save it in your notes folder, first set `path` under `[kbs]` in your config file. See the [example configuration](config.example.toml).

Want AI to group projects by purpose and summarize each one? Sign in to [Codex](https://github.com/openai/codex) and run `stars-to-kbs run --agent codex`. For [Hermes Agent](https://github.com/NousResearch/hermes-agent), replace `codex` with `hermes`.

AI is optional. If you enable it, the tool sends only public repository data to the service by default. Charges may apply. Private repositories still appear in the local index, so check it before sharing.

To update the index, rerun the same command in the same directory. The tool reuses summaries and retries failed batches up to twice by default. **Updates replace the entire note.** The previous version goes in `.cache/previous/`. Keep your own annotations in a separate note.

[PolyForm Noncommercial License 1.0.0](LICENSE) · Commercial use requires separate written permission.
