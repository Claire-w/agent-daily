# 近半年 Agent 技术来源规划

观察窗口为 2026-06-29 至 2026-12-29。以下按可核查的新进展、社区讨论和项目增量选取样本，属于编辑观察名单，未做全网半年关注量排名。具体抓取地址与候选账号见 [sources.json](sources.json)。

| 层次 | 近半年可查线索 | 日报取舍 |
|---|---|---|
| 工程与平台 | [OpenAI 的 Codex 开放运行框架](https://developers.openai.com/blog/codex-as-a-platform)、[Agents API](https://openai.com/index/introducing-the-agents-api/)、[Anthropic 工程栏目 11 月的记忆与评测文章](https://www.anthropic.com/engineering) | 优先工具接口、持久会话、缓存、评测和执行成本改变，区分功能与实测 |
| 开源版本 | [DeepSeek Harness 候选版](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.4.0-rc.1) 增加分任务辅助模型；[Codex 发布页](https://github.com/openai/codex/releases) 含频繁预发布 | 跳过无实质说明的版本，关注影响任务结果的机制 |
| 项目增长 | [12 月 28 日 GitHub Trending 存档](https://github.com/jastfan/github-trending/blob/main/archives/2026-12/2026-12-28.md) 中 MinerU 当日新增 1,076 Star | 只作发现线索。文档解析是否比直接读 PDF 更省、更准，需测同一批复杂版面下的抽取正确率、Token 和延迟 |
| 中文论坛 | [LINUX DO 二分压缩讨论](https://linux.do/t/topic/3442116) | 补充 V2EX、掘金、知乎。优先有复现步骤的工程方法、架构取舍和新项目 |
| 英文论坛 | [Show HN 的 GitDB 自报节省 Token](https://news.ycombinator.com/item?id=50720905) | 补充 LocalLLaMA、ClaudeCode。自报数据不能直接算作独立验证 |
| 个人与团队 | [Simon Willison](https://simonwillison.net/)、[Peter Steinberger](https://steipete.me/about)、[Pi 仓库](https://github.com/earendil-works/pi) | 从作者博文、X、GitHub 交叉查工具选择和工作流，核验版本及时间 |
| 论文 | [Hugging Face 热门论文](https://huggingface.co/papers/trending) | 只有热榜、有实现且查到独立工程复现才入选，保留原文和验证链接 |

## 账号搜索池

- 厂商 X 候选包括 @OpenAIDevs、@AnthropicAI、@GoogleDeepMind、@deepseek_ai、@Alibaba_Qwen。结合官方域名及 GitHub 组织核对身份。
- 研究员、开发者及工程作者候选包括 @karpathy、@simonw、@steipete、@badlogicgames、@hwchase17、@HamelHusain、@swyx。配套 GitHub 关注 karpathy、simonw、steipete、badlogic、hamelsmu 等。
- 每天按类别搜索，账号轮换。尚未逐一验证账号近半年活跃度。X 搜索可能被索引、登录或地区限制，不能视作完整时间线。新项目通过日周榜和社区检索进入候选池，不限固定仓库名单。

以上为初始名单。运行时还会参考近 30 天日报和新来源提名，自动更新订阅和搜索范围。可运行 `python3 daily.py sources` 查询，详见[更新规则](README.md#信息源自动更新)。

## 扩充后的发现渠道

固定 73 个直接采集通道，包括 28 个内容订阅、40 个仓库订阅、日周榜和三组 GitHub 仓库搜索。另有 134 个网页检索配置项，部分与订阅重复。每天轮换检索顺序，实际访问以当日检索记录为准。动态容量仍为仓库 10、X 账号 15、技术网站 10。

| 重点 | 代表入口 | 筛选依据 |
|---|---|---|
| 项目架构与执行循环 | [Addy Osmani](https://addyosmani.com/blog/practical-loop-engineering/)、[Martin Fowler](https://martinfowler.com/articles/harness-engineering.html)、Latent Space | 关注组件职责、循环终止条件和验证成本 |
| Token 与上下文 | [OpenViking](https://github.com/volcengine/OpenViking)、[Context Mode](https://github.com/mksglu/context-mode)、Drew Breunig、Eugene Yan | 如何按需加载工具结果、记忆和外部文档 |
| 工程评测 | [美团技术团队](https://tech.meituan.com/2026/09/10/Agent-Evaluation-White-Paper-01.html)、[Harbor](https://github.com/harbor-framework/harbor)、Inspect AI、Promptfoo | 核实基线、复现条件、真实任务完成率 |
| 中英文一手实践 | InfoQ 中文、开源中国、Show HN、OpenAI、LangChain 和 Hugging Face 开发者论坛 | 优先作者自述、设计文档及开源实现，过滤故障帖和推广 |
| 独立开发者和研究员 | Boris Cherny、Shreya Shankar、Jason Liu、Mert Köseoğlu、yetone、lencx 等 | 用公开索引及 GitHub 作者页搜索，回溯原始项目 |

[GitHub 仓库检索](https://docs.github.com/en/search-github/searching-on-github/searching-for-repositories)检索名称或描述含 coding agent 的非归档、非 Fork 仓库。高星通道筛选近 14 天推送且至少 1,000 星的项目。新项目通道限定近期创建且近期有推送的仓库，按累计 Star 分为 2–99 和至少 100 两组。分别按更新时间和 Star 排序，每组初查 60 条，过滤主题及与订阅、热榜候选重复的仓库，各保留最多 4 条。搜索使用日期粒度的 14 天创建和 2 天推送窗口。累计 Star 不代表增量，必须核实进展首次公开的日期，优先 48 小时内的事件。

内容订阅按来源交替取样，先取各来源第一条，再取第二条，最多 35 篇。版本候选上限仍为 5 条。每期固定 3 个 GitHub 热点项目和 4 条 Coding Agent 编排与底座动态，分栏排序。动态近 48 小时不足时，依次从近 7 天和近 30 天中补选未推送的工程内容，标注原始日期和「近期补选」。
