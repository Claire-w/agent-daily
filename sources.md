# Agent 底座与编排技术来源规划

聚焦 **Agent / 多 Agent 编排、任务与模型调度、上下文与 Token/耗时优化**，保留高工程价值的 Coding Agent 底座场景。具体抓取地址、仓库与搜索词见 [sources.json](sources.json)。

## 四大核心采集面

| 关注面 | 重点来源与仓库 | 筛选重点 |
|---|---|---|
| 多 Agent 编排 | `langgraph`、`openai-agents-python`、`google/adk-python`、`microsoft/agent-framework`、`autogen`、`stablyai/orca`、`crewAI`、`agno`、`agentscope`、`pydantic-ai` | 任务拆解、子代理交接、状态机/DAG 编排、并发隔离与验证闭环 |
| 任务与模型调度 | `litellm`、`tensorzero`、`Portkey-AI/gateway`、`RouteLLM`、`vllm`、`sglang`、Vercel AI Gateway、OpenRouter、LMSYS | 模型路由、大小模型分级协作、成本-延迟-质量权衡与 KV/Prompt 缓存 |
| 上下文、沙箱与评测 | `deepseek-harness`、`Ling-Harness`、`OpenViking`、`context-mode`、`rtk`、`sandbox-runtime`、`e2b`、`OpenSandbox`、`langfuse`、`phoenix`、`promptfoo`、`inspect_ai`、`harbor` | 高保真上下文压缩、按需工具加载（MCP/A2A）、轻量沙箱隔离与可控基准 |
| 工程实践与社区 | Anthropic / OpenAI / Google / Cloudflare / LangChain / 美团工程博客、Simon Willison、Lilian Weng、Hamel Husain、Eugene Yan、Drew Breunig、HN、Reddit、LINUX DO、V2EX | 优先官方一手与可复现量化评测，自动核验 HN/Reddit 互动数与 GitHub 关注度 |

## GitHub 仓库发现与反噪音策略

- **四路定向检索**：分别检索高星编排与底座（`>=2000★`）、高星路由与优化（`>=500★`）、近 30 天新锐底座与编排（`>=25★`）、近 30 天新锐路由与优化（`>=15★`）。
- **严格过滤噪音**：在 `collect.py` 与 `daily.py` 双层过滤 `awesome-*`、纯 Prompt/Skill 集合、无 SPDX 开源许可（如 `NOASSERTION`）的疑似批量仓及垂直业务应用。
- **3 个项目席位配比**：优先选出 **1 个成熟底座 + 2 个飙升热项/新锐工具**，按底座复用价值与工程可用性排序，避免低质量新仓挤占高价值基础设施项目。
