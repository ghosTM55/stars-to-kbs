# stars-to-kbs

[English](README.en.md)

> **🚫 禁止 Claude 使用 · #DeClaude**
>
> 本项目支持 #DeClaude 运动。禁止通过 Claude、Claude Code 或 Anthropic 运营的其他 AI 系统使用本项目。禁止 Anthropic 将本项目用于模型训练、评估或研究。

上次收藏的那个字幕工具叫什么来着？stars-to-kbs 把你的 GitHub Stars 整理成一篇 Markdown 笔记。在 Obsidian 或文本编辑器里搜 `subtitle`，就能找到简介里提到这个词的项目。

## 让 AI 帮你安装

把这段话发给能操作终端的 AI 助手。

> 请从 <https://github.com/ghosTM55/stars-to-kbs> 安装 stars-to-kbs。如果你支持自定义 Skill，请把这个命令行工具配置成同名的本地 Skill。用我已登录的 GitHub 账号，先运行 `stars-to-kbs run --agent none --max-repos 20 --preview`，把预览文件的路径发给我。先别写入知识库。

## 自己安装

在 macOS 或 Linux 上准备好 Git 和 Python 3.11 及以上版本。用 [GitHub CLI](https://cli.github.com/) 登录，或设置环境变量 `GH_TOKEN`。

```bash
git clone https://github.com/ghosTM55/stars-to-kbs.git
cd stars-to-kbs
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
stars-to-kbs init
stars-to-kbs run --agent none --max-repos 20 --preview
```

打开 `.work/preview/GitHub Stars Index.md`，就能看到最多 20 个仓库，按编程语言或主题分组。预览不会覆盖正式笔记。

## 整理全部收藏

运行 `stars-to-kbs run`，默认生成 `output/GitHub Stars Index.md`。想直接存进知识库，先打开 `~/.config/stars-to-kbs/config.toml`，把 `[kbs]` 下的 `path` 设为笔记目录。可参考[配置示例](config.example.toml)。

想让 AI 按用途分类、介绍每个项目？登录 [Codex](https://github.com/openai/codex) 后运行 `stars-to-kbs run --agent codex`。使用 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 时，把 `codex` 换成 `hermes`。

AI 可选，调用可能产生费用。按默认设置，只有公开仓库的资料会发给 AI 服务。私有仓库仍会出现在本地索引里，分享前请先检查。

下次回到项目目录，重新运行同一条命令即可更新。程序会复用已有摘要，失败的批次默认最多重试两次。**更新会替换整篇索引**，上一版保存在 `.cache/previous/`。自己的批注建议写在另一篇笔记里。

[PolyForm Noncommercial License 1.0.0](LICENSE) · 商业使用需另行取得作者书面许可。
