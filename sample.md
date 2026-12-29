# Coding Agent 技术日报 · 2026-12-29

**GitHub 热点项目 · 3**

**1. gstack 用执行证据审查分支代码**<br>
审查分支及未提交代码，用运行结果验证缺陷，再复查自动修复是否有效。<br>
[garrytan/gstack](https://github.com/garrytan/gstack) · 高星 · 146,204 ★ · 12-29

**2. pi-persistent 用测试控制返工**<br>
测试失败就把证据交回代理，即使检查通过也要确认工作区确实发生修改。<br>
[amidrent/pi-persistent](https://github.com/amidrent/pi-persistent) · 新秀 · 4 ★ · 12-17 创建 · 12-29

**3. sandbox-runtime 隔离编程命令**<br>
利用系统沙箱和网络代理限制编程助手执行命令时可读写的文件与可访问域名。<br>
[anthropics/sandbox-runtime](https://github.com/anthropics/sandbox-runtime) · [高增长 · 周增 1,054 ★，约 +13.8%](https://github.com/trending?since=weekly) · 12-29

**编排与底座动态 · 4**

**1. 用合并后结果校准代码审查分流**<br>
用历史变更验证风险判断，让低风险代码减少人工审批，并持续追踪合并后的质量。<br>
[claude.dev](https://claude.dev/blog/our-prs-doubled-every-45-days) · 编排 · 作者自测 · 12-08 · 近期补选

**2. 让编程代理用像素断言验证着色器**<br>
将图形计算的中间结果写进像素，让代理通过自动化断言定位着色器错误。<br>
[Vercel](https://vercel.com/blog/building-vgpu-a-webgpu-library-designed-by-and-for-agents) · [佐证](https://vgpu.sh/) · 底座 · 作者自测 · 12-24 · 近期补选

**3. 团队编程代理如何隔离改码与提交权限**<br>
代理在隔离副本里修改代码，创建拉取请求前暂停审批，每次运行都可追溯。<br>
[LangChain](https://www.langchain.com/blog/how-to-build-a-company-coding-agent) · 编排 · 功能发布 · 12-22 · 近期补选

**4. 用一个月后的代码留存衡量代理产出**<br>
追踪合并代码一个月后的去留，识别代理大量提交背后的返工与协作成本。<br>
[Anthropic](https://www.anthropic.com/institute/scaling-agents) · 底座 · 作者自测 · 12-15 · 近期补选
