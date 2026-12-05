# PromptForge

> 一句短命令 → 一条结合你项目背景、不啰嗦、可以直接粘给 AI 的提示词。

![screenshot](docs/screenshot.png)

## 为什么做这个

给 AI 的指令写太短，它只能靠猜，返工的代价比一次说清楚高得多。可每次手写长提示词又累——而且里面 90% 的内容（技术栈、命名约定、不能动的东西）每次都一样。

PromptForge 把这些**一次性写进工程的背景 md**，之后你只敲一句命令，它负责把该补的补上、该保留的原样保留、拿不准的挑出来问你。

## 特点

- **多工程**：一个工程一份 md 背景，互不干扰
- **不废话**：输出只有 目标 / 背景 / 约束 / 做法 / 完成标准 五段，某段没内容就整段省略
- **不编造**：文件名、路径、资源名一律不许模型自己发明；拿不准的进「待确认」，最多 2 条
- **省 token**：三档长度（≤250 / ≤450 / ≤900 字）。实测编码类任务约 290 字 / 180 tokens
- **纯本地**：零第三方依赖，只用 Python 标准库；API Key 只存在你自己机器上
- **像桌面应用**：双击图标，独立窗口，没有地址栏和标签页

## 快速开始

1. 装 Python 3.8+（Windows）
2. 双击 `launch.vbs`
3. 右上角「设置」→ 填 Base URL 和 API Key → 点「测试」确认可用
4. 左侧「新建工程」→ 切到「项目背景 .md」写下你的背景（也可以直接导入现成的 md）
5. 回到「转换」→ 敲一句命令 → `Ctrl + Enter`

想放到桌面：运行 `python make_shortcut.py`，会在桌面生成带图标的快捷方式。

## 背景 md 怎么写

不用讲究格式，把下面这几块写清楚就够了：

```markdown
# 项目背景

## 我在做什么
一句话说明项目。比如：Unity 恐怖游戏，三个场景：卧室、客厅、阳台。

## 技术栈 / 环境
Unity 2022.3 LTS，C#，URP 管线。美术资产用 Blender 5.0.1 制作。

## 已经定下来的约定
- 交互脚本统一放 Assets/Scripts/Interact/
- 音效走 AudioManager 单例，不要直接 PlayOneShot
- 角色名 Ghost_LongNeck，不许改名

## 现在做到哪了
卧室已摆好床和衣柜，衣柜还是静态模型，没交互。

## 我的偏好
说话简洁，不要客套，结论放前面。
```

背景越长越好吗？不是。**只写「AI 不知道就会做错」的部分**，其余留白。超过 7000 字会被首尾截断。

## 输出长什么样

输入：

```
给卧室衣柜加交互，打开后有吱呀声和冷风
```

输出：

```
目标：为卧室衣柜添加交互，打开时播放吱呀声并触发冷风

约束：
- 交互脚本放 Assets/Scripts/Interact/
- 音效走 AudioManager 单例，禁止直接 PlayOneShot
- 衣柜是静态模型，当前无交互组件

完成标准：
- 玩家靠近按 E 键，衣柜门绕铰链轴旋转打开，动画平滑
- 打开瞬间播放吱呀音效，同时在柜门前方触发一阵冷风粒子
```

注意它**没有**做的事：没有"你是一位资深 Unity 工程师"，没有"请确保代码质量"，没有复述你的技术栈，也没有编造一个不存在的音效文件名。

## 支持哪些模型

任何 OpenAI 兼容接口。已验证 DeepSeek、通义千问（DashScope compatible-mode）。

| 服务 | Base URL | 模型示例 |
|---|---|---|
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| 本地 Ollama | `http://127.0.0.1:11434/v1` | `qwen2.5` |

## 文件都放在哪

```
prompt-forge/
├─ server.py           本地服务 + 提示词规则（想改风格就改这里）
├─ ui/index.html       界面
├─ launch.vbs          启动器
├─ make_shortcut.py    生成桌面快捷方式
├─ gen_icon.py         生成图标
└─ app.ico             图标
```

**你的数据不在代码目录里**，都在 `%LOCALAPPDATA%\PromptForge\`：

```
config.json            API 配置（含 Key，别外传）
projects.json          工程列表
projects/<id>.md       各工程背景正文
browser-profile/       应用窗口的独立浏览器配置
```

想换位置，设环境变量 `PROMPTFORGE_DATA` 指到别处即可。

## 端口

默认 `127.0.0.1:8765`，被占用时自动往后顺延。访问日志在 `access.log`（超过 200KB 自动清空），用来排查「双击没反应」。

## 已知限制

- 仅 Windows（启动器依赖 `wscript`，窗口用 Edge/Chrome 的 `--app` 模式）
- 没有提示词历史记录
- 单机单实例
