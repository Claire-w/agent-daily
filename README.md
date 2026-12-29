# Agent 技术日报

用当前 WSL 中的 Python 3.12 标准库和已登录的 Codex CLI 工作。Windows 任务计划程序每天北京时间 08:35 启动采集，09:00 调用飞书群机器人。使用本机 Codex 账户额度，正常每天一次联网调研。未部署远程服务。

## 安装与验证

在已登录 Windows 用户的普通 WSL 终端执行。需要 Windows 时区为中国标准时间、允许 WSL 互操作、已安装当前版本 Codex CLI 并允许联网搜索。

```bash
cd agent-daily
# 首次克隆后填写群机器人地址。保留已有配置。
if [ ! -e .env ]; then
    install -m 600 .env.example .env
    nano .env
fi
./install.sh
```

脚本检查配置、时区、登录和离线测试，注册并查询两个同名可更新任务 AgentDaily-用户名-prepare 和 AgentDaily-用户名-send。成功后请确认两次查询返回的下次运行时间。它们只在用户已登录时运行，机器关机、休眠、网络不通、Windows 禁用任务、代理或登录失效都可能漏报。运行时沿用本机 ~/.config/wsl-proxy.env（如存在）。如采集失败，09:00 会补采一次，可能晚到。若补采也失败，记录日志，不发旧稿。

```bash
python3 daily.py check      # 仅检查配置格式
python3 -m unittest -v      # 离线测试，无群消息
python3 daily.py prepare    # 立即联网生成今天的日报，消耗 Codex 额度
python3 daily.py preview    # 仅预览今天的未发送稿
python3 daily.py send       # 立即发送今天的稿件，成功后当天跳过
./install.sh remove         # 删除两个定时任务，保留存档和配置
```

每日本地记录在 state/YYYY-MM-DD.{md,json,log,sent}。JSON 包含渠道异常、热榜快照、实际检索覆盖及文章；log 为计划任务输出；sent 仅在飞书返回成功后落盘。先检查群中有无消息，再决定是否重发超时请求。Webhook 无法保证在远端收件后、本地写入前意外中断时恰好一次。没有入选内容时发送简短空报，检索完全失败则不发送。

## 配置

- .env 已加入忽略列表。用 FEISHU_WEBHOOK 配置地址，启用签名时增加 FEISHU_SECRET，每行 KEY=value，不带引号，权限 600。若使用飞书关键词校验，可配置「Agent 技术日报」。群机器人只发到其所在群。详见[飞书自定义机器人指南](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot)。
- sources.json 控制订阅、GitHub 仓库和检索名单，editor.md 控制选题和证据规则，schema.json 定义模型输出。修改后无需重装。公开资料会发给 Codex 分析，Webhook 不进入检索提示词。每次运行使用临时工作目录、只读沙箱、禁用 Shell 和应用工具。
- 对照 [样报](sample.md) 与 [来源规划](sources.md)。样报独立存放，不会作为今日稿误发。

## 编辑和去重

先并发抓取 8 个 RSS、21 个 Release Atom 和 GitHub 日周榜。RSS 和版本只取近 48 小时，最多 40 个标题，热榜按对应周期新增 Star 排序，各保留至多 8 个候选。模型再用实时搜索核实原文，社区和 X 无需登录，只覆盖公开索引。跨天向编辑提供最近 36 条已发记录，并以最近 30 天的事件 ID、标题和规范化 URL 做精确去重。语义去重、来源判断和论文工程验证依赖模型，不能保证无误。

每天最多 6 条，每个来源名最多 2 条。论文必须有独立实测标记和第二链接，且至少搭配 4 条工程动态。每条写明适用条件、证据等级、相对基模的预期收益和可执行对照实验。

设计参考 [TrendRadar](https://github.com/sansan0/TrendRadar) 的多源采集和推送分离、[Tech News Digest](https://github.com/draco-agent/tech-news-digest) 的主题配置与数量上限、[Daily Hot Tracker](https://github.com/reformdai/daily-hot-tracker) 的跨天记忆和来源多样性。这里单独实现，无需部署三个项目。
