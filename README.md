# Agent 底座与编排技术日报

用当前 WSL 中的 Python 3.12 标准库和已登录的 Codex CLI 工作。Windows 任务计划程序每天北京时间 08:35 启动采集，09:00 调用飞书群机器人。使用本机 Codex 账户额度，正常每天一次联网调研。未部署远程服务。

聚焦 **调用已有基模 API 开发** 的 **Agent / 多 Agent 编排、任务与模型调度与工作流体验底座**（核心命题：**在无法改变基模的前提下，如何通过自研底座让用户获得更好的模型与工作流使用体验**；**优先多维综合命中方案**，覆盖 `省Token`、`降耗时`、`提质量`、`优体验` 四大协同维度；硬排除自部署模型推理框架/多卡 GPU 集群加速，克制 Coding Agent 占比 ≤3 条）。

## 安装与验证

```bash
cd agent-daily
if [ ! -e .env ]; then
    install -m 600 .env.example .env
    nano .env
fi
./install.sh
```

```bash
python3 daily.py check      # 仅检查配置格式
python3 -m unittest -v      # 离线测试，无群消息
python3 daily.py prepare    # 立即联网生成今天的日报，消耗 Codex 额度
python3 daily.py preview    # 仅预览今天的未发送稿
python3 daily.py send       # 立即发送今天的稿件，成功后当天跳过
./install.sh remove         # 删除两个定时任务，保留存档和配置
```

可选环境变量：`GITHUB_TOKEN` 用于提升 GitHub 仓库搜索与公开数据核验速率（不会传入 Codex 提示词或子进程环境）。

## 飞书发送失败重试

定时推送和手动执行 `python3 daily.py send` 共用重试逻辑。遇到飞书错误码 `19006`、`11232`、`429`、HTTP 429、DNS 解析失败或连接被拒绝时，依次等待 30 秒、60 秒、180 秒，最多发送 4 次。使用同一份日报，启用签名时每次重新生成时间戳和签名。重试间隔在 `daily.py` 的 `SEND_RETRY_DELAYS` 中配置。

超时、连接中断、响应无法解析或其他错误会停止自动重试。请先核对群消息，确认未收到且故障已排除后再手动发送。定时任务将失败时间、尝试次数和可用的脱敏报错写入 `state/YYYY-MM-DD.log`。只有飞书返回成功才写入当天的 `.sent` 文件，当天再次执行会跳过。

## 三段式高信噪比配额（Top 5 周涨星榜 + 3–4 项目 + 4 条 RSI 资讯 + SOL-ExecBench Top 5）

第一、二部分以 API 调用侧可控的 Agent 底座、多 Agent 编排、任务调度、工作流体验与 Harness-RSI 开源框架为主线；第三部分专注 **Harness-RSI（Agent 底座递归自我改进）前沿资讯** 与 **NVIDIA SOL-ExecBench（B200 235 题 GPU 算子 Speed-of-Light）实时榜单 Top 5 方法深度拆解**。严格排除纯自部署推理服务引擎（vLLM/SGLang/llm-d/TensorRT-LLM/llama.cpp 等非 Agent Harness 更新）、垃圾 Prompt 合集、Awesome 列表与无机制价值的常规版本公告。

### 1. GitHub Agent 周涨星榜 · Top 5
整合 GitHub Weekly Trending（全站 + Python / TypeScript / Rust / Go）真实周涨星快照，筛选「在已有基模/Skill 下，通过该工具显著提升 Agent 使用体验」的前 5 名开源项目，严格按周涨星数降序展示（不与后两栏或 7 天去重互斥，保证榜单真实完整，程序硬校验快照星数零编造）。每条仅附一句话简洁介绍（无 `>` 引用框）。

### 2. 开源底座与热门项目（3–4 个）
优先 **至少 1 个成熟底座 + 至少 2 个飙升热项/新锐工具**，按 `technical_score` 与实测可信度加分排序（额外第 4 席需满足 `>=80` 质量门禁）：
- **成熟底座**：累计 ≥ 1,000 ★、且**必须具备近 14 天内可核实的新机制/新架构/新基准进展**（带近期进展直链，拒绝无动态存量老仓轮播）。
- **飙升热项**：来自 GitHub 日/周 Trending 快照，满足日增 ≥ 1%、周增 ≥ 5% 或单周期净增 ≥ 300 ★，保留同一快照增量与榜单链接。
- **新锐工具**：近 30 天内首次开源、累计 ≥ 20 ★、具备明确 SPDX 开源许可证与完整代码实现的底座项目。

### 3. Harness-RSI 与 SOL-ExecBench 专题（4 条 RSI 资讯 + SOL-ExecBench Top 5 及方法分析）
- **3.1 Harness-RSI 相关资讯（4 条）**：按 `RSI机制` / `RSI评测` / `打榜实战` 分类，工程博文、技术报告与学术论文并重（优先近 7 个自然日，缺额从近 30 天高分高讨论度条目补选并标注「近期补选」），每个来源名最多 2 条。每条均附可点击标题与 `[原文]` / `[论文原文]` 原始直链；论文简介附近期公开平台讨论度，`collect.py` 自动将 HF Daily Papers 中的 RSI/算子打榜论文置顶并通过 HF Papers API 与 HN Algolia 反查核验互动数。
- **3.2 SOL-ExecBench 榜单 Top 5 及方法分析**：`collect.py` 直接调用 `research.nvidia.com/benchmarks/sol-execbench` 官方 B200 v1.1 四赛道（`L1 94 + L2 82 + Quant 33 + FlashInfer 26 = 235` 题）公开 API 计算全套加权 SOL Score 总榜 Top 5，`daily.py` 硬校验团队名、排名、总分与各赛道得分零编造；同时逐一检索公开技术博客/论文/代码拆解其 Agent Harness 与优化方法（未公开方案如实标注 `未公开细节` 并基于四赛道分数画像分析），并在底部附单赛道榜首速览。

## 飞书 Markdown 卡片（外层抓重点 + `>` 引用框收细部）

顶部展示 `关注点命中` 与 `实测依据占比`，随后依次展示「周涨星榜 → 开源项目 → Harness-RSI 资讯 → SOL-ExecBench Top 5」：
- **周涨星榜**：紧凑列表（项目名 + 周涨星 + 一句话介绍，不使用 `>` 引用框）。
- **开源项目 / Harness-RSI 相关资讯（两层视觉呈现）**：
  - **外层（扫一眼抓重点）**：
    1. **标题行**：`【综合·维度 / 单维度 · 栏目】标题`（带原始直链）
    2. **简短总结**：直接呈现一句简短重点总结与落地建议（无前缀标签）
    3. **来源与热度**：`来源层级 · [原文]/[论文原文]/近期进展/佐证链接 · 可信星级 · 可点击热度 · 日期`
  - **`>` 引用框内（展开看简介与实测依据）**：
    4. `> 简介：...` 完整实现机制（论文附近期公开平台讨论度与关注焦点）
    5. `> 依据：...` 量化实测收益、基线与适用局限/代价
- **SOL-ExecBench Top 5 及方法分析**：外层展示排名、总分、通过题数、一句话核心方法结论及四赛道得分/方案链接；`>` 引用框内展示 `> 方法分析：...`。

## 配置入口

| 要调整的内容 | 配置入口 |
|---|---|
| 一手 RSS（含 E2B/Fly.io/TensorZero/Promptfoo/MCP/HN AI 热帖）、核心底座仓与 6 路 GitHub 搜索 | [sources.json](sources.json) |
| 选题边界、防贴假标签、二手溯源、分数分档锚点与落地建议规范 | [editor.md](editor.md) |
| 结构化输出字段定义 | [schema.json](schema.json) |
| 采集、HF Daily Papers API、硬噪音过滤、社区水帖拦截与热度补全 | [collect.py](collect.py) |
| 3–4/4–6 弹性配额、绝对对数+实测打分、栏目/领域均衡与飞书卡片渲染 | [daily.py](daily.py) |
| 近 30 天动态权威源自动发现与淘汰（`repo:`/`gh:`/`x:`/`site:`） | [source_pool.py](source_pool.py) |

> **7 天去重策略**：`daily.history()` 仅对近 7 天 `.sent` 推送记录去重，超出 7 天后若持续走红或有重要新进展可再次入选，确保读者紧跟当前热点主线。
