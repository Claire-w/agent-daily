# Agent 底座与编排技术日报 · 2026-12-29

**关注点命中**：省Token 3 · 降耗时 2 · 提质量 1 · 综合 1（项目 3 · 动态 4）

**开源底座与热门项目 · 3**

**1. 【省Token · 成熟底座】LiteLLM 统一多模型路由与预算限流网关**<br>
提供百余模型统一代理，支持按延迟与失败率自动路由、预算上限与提示词缓存透传。<br>
依据：适合多模型底座直接集成，降低切换与容错研发成本；高并发场景需关注代理层额外延迟。<br>
[BerriAI/litellm](https://github.com/BerriAI/litellm) · 成熟底座 · 24.8k ★ · 任务模型调度 · ★☆☆ 功能发布 · 12-29

**2. 【降耗时 · 飙升热项】sandbox-runtime 轻量级 OS 沙箱隔离执行**<br>
无需容器即可通过操作系统级文件系统与网络代理策略限制 Agent 工具执行的读写与外连边界。<br>
依据：相对 Docker 沙箱启动开销极低，利于降低工具调用延迟；当前处于研究预览阶段，需精细配置策略。<br>
[anthropics/sandbox-runtime](https://github.com/anthropics/sandbox-runtime) · [飙升热项 · 周增 +1,054 ★（+13.8%，总 8,707 ★）](https://github.com/trending?since=weekly) · 工具与沙箱执行 · ★☆☆ 功能发布 · 12-29

**3. 【综合 · 新锐工具】Ling-Harness 长时程压缩保真与验证底座**<br>
基于轻量运行时构建确定性输出守卫、高保真上下文压缩与多轮验证闭环，面向数小时长任务。<br>
依据：MIT 开源完整代码，针对长链路上下文膨胀和跑偏设计；刚开源尚缺第三方多基准独立对照。<br>
[inclusionAI/Ling-Harness](https://github.com/inclusionAI/Ling-Harness) · [新锐工具 · 12-23 开源 · 122 ★](https://github.com/inclusionAI/Ling-Harness/blob/main/LICENSE) · 上下文与Token · ★★☆ 作者自测 · 12-29

**编排、调度与底座动态 · 4**

**1. 【省Token · 调度】Vercel AI Gateway 上线任务自动模型路由**<br>
网关按请求特征自动选择最匹配模型与推理供应商，统一处理降级回退与延迟优化。<br>
依据：免去业务侧手写路由规则，兼顾成本与可用性；官方未披露跨任务公开评测数据，黑盒路由可控性有限。<br>
官方一手 · [Vercel](https://vercel.com/changelog/auto-routing-now-available-on-ai-gateway) · ★☆☆ 功能发布 · [HN 165赞/58评](https://news.ycombinator.com/item?id=42000001) · [GitHub 33.0k关注](https://github.com/vercel) · 12-27

**2. 【降耗时 · 底座】Cloudflare 用 TEPD 分离架构扩展多模态推理**<br>
在传统 Prefill/Decode 分离基础上进一步解耦视觉编码与路由，提升长上下文吞吐并降低尾延迟。<br>
依据：官方实测显著改善混合负载下的吞吐与尾延迟；仅适用于自建推理集群，纯调用外部 API 难以直接复用。<br>
官方一手 · [Cloudflare](https://blog.cloudflare.com/tepd-disaggregation) · ★★☆ 官方实测 · [HN 94赞/27评](https://news.ycombinator.com/item?id=42000002) · [GitHub 42.1k关注](https://github.com/cloudflare) · 12-24

**3. 【省Token · 调度】JiuwenRouter 模型路由在双榜实现不降质降本**<br>
通过轻量路由分类器评估查询难度，将简单请求分流至小模型、复杂推理保留给强模型。<br>
依据：在公开路由双榜取得第一，质量持平前提下显著降本；偏重单轮基准评测，多轮工具调用泛化待验证。<br>
官方一手 · [openJiuwen](https://www.qbitai.com/2026/12/519915.html) · ★★☆ 官方实测 · 暂无公开讨论热度 · 12-28

**4. 【提质量 · 编排】LangChain 拆解多任务 Agent 的沙箱与审批编排**<br>
在独立沙箱副本执行任务修改，对外高风险动作前挂起等待人工审批，并记录完整执行轨迹。<br>
依据：清晰给出生产级编排权限边界与可观测设计；人工审批会拉长端到端耗时，未附量化效率对比。<br>
官方一手 · [LangChain](https://www.langchain.com/blog/how-to-build-a-company-coding-agent) · ★☆☆ 功能发布 · [GitHub 24.4k关注](https://github.com/langchain-ai) · 12-23
