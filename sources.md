# 近半年 Agent 技术来源规划

观察窗口为 2026-06-29 至 2026-12-29。以下按可核查的新进展、社区讨论和项目增量选取样本，属于编辑观察名单，未做全网半年关注量排名。具体抓取地址与候选账号见 [sources.json](sources.json)。

| 层次 | 近半年可查线索 | 日报取舍 |
|---|---|---|
| 工程与平台 | [OpenAI 的 Codex 开放运行框架](https://developers.openai.com/blog/codex-as-a-platform)、[Agents API](https://openai.com/index/introducing-the-agents-api/)、[Anthropic 工程栏目 11 月的记忆与评测文章](https://www.anthropic.com/engineering) | 优先工具接口、持久会话、缓存、评测和执行成本改变，区分功能与实测 |
| 开源版本 | [DeepSeek Harness 候选版](https://github.com/deepseek-ai/deepseek-harness/releases/tag/dsh-v0.4.0-rc.1) 增加分任务辅助模型；[Codex 发布页](https://github.com/openai/codex/releases) 含频繁预发布 | 跳过无实质说明的版本，关注影响任务结果的机制 |
| 项目增长 | [12 月 28 日 GitHub Trending 存档](https://github.com/jastfan/github-trending/blob/main/archives/2026-12/2026-12-28.md) 中 MinerU 当日新增 1,076 Star | 只作发现线索。文档解析是否比直接读 PDF 更省、更准，需测同一批复杂版面下的抽取正确率、Token 和延迟 |
| 中文论坛 | [LINUX DO 二分压缩讨论](https://linux.do/t/topic/3442116) | 补充 V2EX、掘金、知乎。优先失败案例、复现步骤和上下文痕迹 |
| 英文论坛 | [Show HN 的 GitDB 自报节省 Token](https://news.ycombinator.com/item?id=50720905) | 补充 LocalLLaMA、ClaudeCode。自报数据不能直接算作独立验证 |
| 个人与团队 | [Simon Willison](https://simonwillison.net/)、[Peter Steinberger](https://steipete.me/about)、[Pi 仓库](https://github.com/earendil-works/pi) | 从作者博文、X、GitHub 交叉查工具选择和工作流，核验版本及时间 |
| 论文 | [Hugging Face 热门论文](https://huggingface.co/papers/trending) | 只有热榜、有实现且查到独立工程复现才入选，保留原文和验证链接 |

## 账号搜索池

- 厂商 X 候选包括 @OpenAIDevs、@AnthropicAI、@GoogleDeepMind、@deepseek_ai、@Alibaba_Qwen。结合官方域名及 GitHub 组织核对身份。
- 研究员、开发者及工程作者候选包括 @karpathy、@simonw、@steipete、@badlogicgames、@hwchase17、@HamelHusain、@swyx。配套 GitHub 关注 karpathy、simonw、steipete、badlogic、hamelsmu 等。
- 每天按类别搜索，账号轮换。尚未逐一验证账号近半年活跃度。X 搜索可能被索引、登录或地区限制，不能视作完整时间线。新项目通过日周榜和社区检索进入候选池，不限固定仓库名单。
