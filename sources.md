# Agent 底座与编排技术来源规划

聚焦 **调用已有基模 API 开发** 的 **Agent / 多 Agent 编排、任务与模型调度、API 侧并发与延迟优化、上下文与 Token 优化** 底座工具（**硬排除自部署模型推理框架、多卡集群调度与 GPU/TPU/NPU 算子优化**，克制 Coding Agent 占比）。具体抓取地址、仓库与搜索词见 [sources.json](sources.json)。

## 四大核心采集面

| 关注面 | 重点来源与仓库 | 筛选重点 |
|---|---|---|
| 多 Agent 编排 | `langgraph`、`openai-agents-python`、`google/adk-python`、`microsoft/agent-framework`、`autogen`、`crewAI`、`agno`、`agentscope`、`pydantic-ai`、`future-agi/omega` | 任务拆解、子代理并发调度（Fan-out/Fan-in）与交接、状态机/DAG、并发隔离与验证闭环 |
| 任务与模型调度 | `litellm`、`tensorzero`、`Portkey-AI/gateway`、Vercel AI Gateway、OpenRouter、openJiuwen | API 侧模型路由、步骤级 Prompt 缓存亲和路由、快慢模型分流、延迟感知 Failover 与成本-质量帕累托优化 |
| 上下文、沙箱与评测 | `deepseek-harness`、`Ling-Harness`、`NVIDIA/NOCA`、`headroom`、`mirabase`、`OpenViking`、`context-mode`、`rtk`、`sandbox-runtime`、`e2b`、`OpenSandbox`、`langfuse`、`phoenix`、`promptfoo`、`inspect_ai`、`harbor` | 高保真上下文压缩与预算编译、按需工具加载（MCP/A2A）、毫秒微虚机冷启动与双轨评测审计 |
| ADE 与工作流范式 | `stablyai/orca`、`pingdotgg/t3code`、`mira-terminal.com`、`paperclipai/paperclip`、`multica-ai/multica`、`garrytan/gstack`、`obra/superpowers`、`mattpocock/skills`、`affaan-m/ECC`、X 一线创始人（Theo/Matt Pocock/Garry Tan/Obra/Karpathy 等） | 多 Agent 工作台交互范式、并发 Worktree 分诊、工程级 Skill/验证工作流与低心智负担人机协同 |
| 工程实践、论文与社区 | `E2B`、`Fly.io`、`Promptfoo`、`MCP Blog`、Anthropic/OpenAI/Google/Cloudflare/LangChain/Manus/METR/美团博客、`HF Daily Papers API`、`HN AI 热帖`、知名作者博客 | 优先一手实测与独立基准，硬拦截自部署推理引擎与社区水帖，二手媒体优先溯源原厂 |

## GitHub 仓库发现与反噪音策略

- **七路精准定向检索**：分别检索高星 ADE 与工作台、高星编排与底座、高星路由与网关、高星上下文与沙箱、新锐路由与网关、新锐编排与底座、新锐压缩与沙箱。
- **分级过滤与自部署推理防火墙**：`SELF_HOSTED_INFERENCE` 双层硬拦截 `vLLM`/`SGLang`/`llm-d`/多卡集群/量化解码与纯训练论文；`HARD_NOISE_REPO` 无条件拦截 `awesome-*`、免费额度聚合仓、短剧/3D 建模等噪音；同时通过 `TRUSTED_WORKFLOW_OWNERS` 与万星豁免精准放行一线创始人高口碑工程工作流/Skill 仓（如 `mattpocock/skills`、`obra/superpowers`、`garrytan/gstack`），仍拦截普通搬运型低星 skills 噪音。
- **3–4 个项目席位配比**：优先 **至少 1 个成熟底座（须带近 14 天新进展直链）+ 至少 2 个飙升热项/新锐工具**，结合 `technical_score` 与实测可信度加分排序。
