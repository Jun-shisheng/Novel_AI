# Novel AI — Word 写作助手

在 Microsoft Word 旁打开悬浮写作台。你可以先想几条情节走向，挑一条起草，自己改稿或请 AI 审校，再决定是否写入 Word。旧版全局快捷键仍可用。

## 从写作台开始

1. 在 Word 中打开稿件，双击 `启动.bat`。首次使用可从 **更多 → 设置 API Key** 配置模型密钥。用 **收起** 最小化窗口，点击任务栏图标或按 `Ctrl+Alt+空格` 恢复。
2. 可选 **本书风格**，填写视角、节奏、对白习惯或禁忌。也可以在 Word 中选一段自己的文字，点 **从 Word 选区填入**，再保存。风格说明和样文分别限 2000、4000 字，按已保存文档的完整路径单独存储。清空两栏后保存即可删除。
3. 把光标放到续写位置，填入本场要求，例如「他已经看出信被拆过，但不要当面揭穿」。点 **找 3 个走向** 查看不同的事件、人物选择和后果。用 **排除** 去掉不合适的方向，或用 **换一组走向** 避开整组。本场最多记住最近 12 条排除记录。去重会检查文字相似度，仍可能出现意思相近的路线。
4. 选定后点 **按选择起草**。已有想法时可跳过规划，点 **直接起草**。候选稿可以编辑、复制、放弃，或点 **审校候选** 查看带原文依据的建议。审校不会自动修改稿件。想换个方向时点 **换个思路**，会重新规划并在本场保留上一稿供对照。直接起草的稿件会截取开头和结尾作为要避开的情节示例。
5. **采纳并插入** 会在最初的光标位置或选区末尾续写。润色和改写需先选中正文，**采纳并替换** 只替换原选区。切换或重开文档、另存为、修改正文都会触发写入检查。位置失效时可复制候选稿，放弃后重新定位。

**审校** 也能单独检查 Word 选区。大纲、角色卡、作品库、生成全文概要等工具都在 **更多** 里。点击 **停止** 会丢弃当前任务的结果，已发送到模型的请求仍可能计费。

### 规划、写作与审校

三个角色分步调用同一个已配置的模型，作者决定何时进入下一步。规划结果若缺项或过于相似，会重新请求一次。每次请求只使用当前步骤需要的材料，未采纳的候选稿不会写入作品概要。

写作台从当前 Word 正文中检索与人物、事件和本次要求相关的较早段落，默认最多 4 段。可在 **更多 → 查看本次引用的前文** 核对章节与段号。搜索在本机完成，发给模型的材料可能包括命中的摘录、附近前后文、选区、样文、写作要求和候选稿。为避免把后续章节的状态提前套用到当前场景，写作台不自动带入全书剧情概要。可用 `memory_enabled` 关闭远处段落检索。

## 快捷键与原有功能

快捷键润色、改写和流式续写会沿用原先的直接写入方式。如需先看候选稿，请使用写作台的按钮。

| 快捷键 | 功能 |
|--------|------|
| `Ctrl+Alt+空格` | 收起或恢复悬浮写作台 |
| `Ctrl+Shift+E` | 润色选中文本（扩写、优化表达，比例可在配置中调整） |
| `Ctrl+Shift+Enter` | 续写 / 停止（从光标处流式生成） |
| `Ctrl+Shift+G` | 分析全文生成概要（角色、情节线、伏笔、世界观、风格标签） |
| `Ctrl+Alt+R` | 按指定风格改写选中文本（简洁、文艺、悬疑、古风等） |
| `Ctrl+Alt+L` | 按目标字数续写（100–5000 字） |
| `Ctrl+Alt+O` | 生成章节大纲（长文自动分段汇总） |
| `Ctrl+Alt+P` | 角色卡：梗概、当前状态、目标、冲突、人物关系、后续发展 |
| `Ctrl+Alt+Z` | 撤销上一次 AI 修改（一键恢复原文） |
| `Ctrl+Alt+M` | 作品库：查看、编辑、导出、导入、删除各文档概要 |
| `Ctrl+Alt+N` | 故事记忆：当前状态、章节记忆、重建本地检索索引 |
| `Ctrl+Alt+V` | 查看最近一次连贯性检查结果，可让 AI 修正并替换 |
| `Ctrl+Alt+U` | 开启/关闭自动概要更新 |
| `Ctrl+Alt+K` | 设置 DeepSeek API Key |
| `Ctrl+Alt+H` | 查看全部快捷键 |
| `Ctrl+Alt+Q` | 退出 WordAI |

### 角色卡

`Ctrl+Alt+P` 打开结构化的角色卡，包含：

- **主角**：姓名、梗概、当前状态、目标、冲突、后续发展
- **人物**：角色定位、人物梗概、关系、后续发展
- **角色关系**：角色 A ↔ 角色 B 的关系及变化（如「师徒 → 决裂 → 和解」）

概要中已有角色信息时直接展示；点击「AI 完善角色卡」会结合概要与正文补齐梗概、关系和后续发展，确认后点「保存到概要」写回。

### 概要系统

- AI 分块分析全文，提取主角、人物关系、伏笔、世界观、风格标签，存入本地 SQLite。
- 快捷键润色、续写、改写以及大纲、角色卡会使用概要。
- 多个文档按文件路径自动区分，切换小说不会混淆概要。
- **自动更新**：保存文档后，如果新增内容超过阈值（默认 1200 字），且距上次更新超过最小间隔（默认 60 秒），会在后台增量更新概要，不必整本重算。
- **作品库**（`Ctrl+Alt+M`）：按文档查看/编辑概要 JSON，支持导出、导入和删除。导出文件包含覆盖位置，导入后可继续自动更新。

> 自动更新只处理文档末尾的新增内容；如果大幅修改了前文，建议按 `Ctrl+Shift+G` 重新生成。

### 快捷键重复生成时的变化

对同一段落重复润色、改写，或在同一起点重复续写时：

- 每次会随机切换创作侧重点（环境、心理、动作、对话、句式节奏等）
- 上一次生成的内容会作为「避免重复」参考传给模型
- 润色/改写温度提高到 0.9，降低输出趋同

因此撤销后重新执行，通常会得到另一种写法，而不是原样重放。

### 故事记忆（章节级 + 当前状态）

生成或自动更新概要时，AI 会为每段正文额外提取：

- **本段概要**：这一段发生了什么
- **本段结束状态**：时间、地点、在场人物、关键物品、未解决线索、关系变化
- 全局概要中的主角、情节线、伏笔、世界观也会并入当前状态

这些内容存入本地 SQLite，并在润色、改写、续写时作为「事实约束」注入提示词。`Ctrl+Alt+N` 可以查看当前状态和全部章节记忆；「重建检索索引」只重建本地检索，不调用 AI。

### 本地检索（BM25，零依赖）

- 正文按约 1200 字分块，使用中文二元组 + 英文单词建立本地索引
- 优先使用 SQLite FTS5，不可用时退回纯 Python BM25
- 根据当前上下文里的角色名、地点、关键词召回最相关的过往段落，作为「相关前文」注入
- 自动排除当前正在处理的段落，避免把原文再喂回给模型
- 不需要向量库、嵌入模型或额外 Python 依赖

### 快捷键写入后的连贯性自检

润色、改写、续写完成后，会额外做一次低温检查（默认开启）：

- 对照当前状态、章节记忆和相关前文，只报告**明确矛盾**：人物状态、时间、地点、物品、关系、设定、情节因果
- 有问题时只在 Word 状态栏提示，不弹窗；按 `Ctrl+Alt+V` 查看详情
- 可以在查看窗口里让 AI 只修正矛盾并替换原文；原文已变化时会拒绝覆盖
- 每次检查会增加一次 API 调用，可在 `config/settings.json` 设置 `consistency_check: false` 关闭

### 能做到什么、做不到什么

这些机制能明显减少「人物瞬移、死人复生、伏笔丢失、长文后段忘设定」等问题，但**不能彻底消除幻觉**：

- 检索可能召回过期或无关段落；摘要会压缩丢失细节
- 状态是 AI 提取的，可能有错；大段修改前文后建议重新生成概要
- 自检也可能漏掉矛盾，或把合理创作误判为问题
- 冲突时以当前正文为准；重要设定建议在作品库里手动修正概要

### 撤销

- 写作台 **撤销** 或 `Ctrl+Alt+Z` 可恢复最近一次 AI 修改前的文字。替换选区可能改变局部字符格式，如需连同格式一起恢复，优先使用 Word 自带的撤销。
- `Ctrl+Z`：AI 写入被包在 Word 自定义撤销记录中，一次即可整段撤销。
- Word 正文有改动、文档重新打开或正在流式续写时，写作台会拒绝自动撤销，避免覆盖新内容。

### 界面

- 连贯性检查、故事记忆、角色卡、作品库、改写风格、按字数续写、API Key 等窗口采用现代化界面，跟随系统自动切换深色/浅色。
- 写作台可切换置顶。`Esc` 会停止正在进行的写作台任务，空闲时收起窗口。关闭写作台会退出 WordAI。

## 安装

### 一键安装（推荐）

双击 `安装.bat`。脚本会自动：

1. 查找兼容的 Python（3.11 / 3.12）
2. 创建 `backend\venv`
3. 安装依赖
4. 创建 `config`、`logs` 目录

> 项目锁定 `pywin32==308` 等依赖，暂不支持 Python 3.14。若默认 `python` 是 3.14，请安装 Python 3.11/3.12；`安装.bat` 会自动优先使用 `py -3.12` / `py -3.11`。

### 手动安装

```bash
git clone https://github.com/Jun-shisheng/Novel_AI.git
cd Novel_AI

py -3.11 -m venv backend\venv
backend\venv\Scripts\pip install -r backend\requirements.txt
```

## 使用

- `启动.bat`：无控制台窗口启动（日常使用）。
- `start.bat`：带控制台启动（调试用，关闭窗口即退出）。

写作台可以直接使用当前文档。如需建立章节记忆或使用自动概要更新，先在 **更多 → 生成全文概要** 中生成一次概要。

## API Key

项目不包含任何 API 密钥。

1. 获取 DeepSeek API Key：[platform.deepseek.com](https://platform.deepseek.com) → API Keys → 创建。
2. 在写作台 **更多 → 设置 API Key** 中填入，或使用 `Ctrl+Alt+K`。
3. 密钥加密存储在本地 `config/settings.json`，不会上传 GitHub。

也可以直接编辑 `config/settings.json` 的 `api_key` 字段（首次启动后会生成该文件）。

## 配置

配置文件：`config/settings.json`

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `api_key` | `""` | DeepSeek API Key（加密存储） |
| `api_base_url` | `https://api.deepseek.com/v1` | OpenAI 兼容接口地址 |
| `model` | `deepseek-chat` | 模型名 |
| `continue_before_chars` | `3000` | 续写时读取的光标前文长度 |
| `continue_after_chars` | `500` | 续写时读取的光标后文长度 |
| `polish_before_chars` | `500` | 润色/改写时读取的前文长度 |
| `polish_after_chars` | `200` | 润色/改写时读取的后文长度 |
| `polish_expand_ratio` | `1.3` | 润色扩写比例（1.3 = 增加约 30%） |
| `auto_summary_update` | `true` | 是否自动增量更新概要 |
| `auto_summary_threshold` | `1200` | 触发自动更新的新增字数阈值 |
| `auto_summary_min_interval` | `60` | 两次自动更新的最小间隔（秒） |
| `memory_enabled` | `true` | 是否注入章节记忆/状态/本地检索结果 |
| `memory_retrieve_top_k` | `4` | 每次检索注入的相关段落数 |
| `memory_recent_chapters` | `3` | 注入的最近章节记忆条数 |
| `consistency_check` | `true` | 生成后是否做连贯性自检 |

## 数据与日志

| 路径 | 内容 |
|------|------|
| `.ai-writing/summaries.db` | 各文档风格说明与样文、概要、风格标签、自动更新位置、章节记忆、当前状态、检索索引 |
| `config/settings.json` | 配置与加密后的 API Key |
| `logs/word_ai.log` | 启动器日志 |
| `logs/backend.log` | 后台服务日志 |

以上路径均已加入 `.gitignore`。

## 架构

```
启动.bat / start.bat
      │
      └── word_ai.py（启动器，Python 主线程）
            ├── writing_panel.py（悬浮写作台、走向选择、候选稿与审校）
            ├── studio_client.py（本书风格、任务取消与结果回调）
            ├── studio_word.py（捕获文档与位置、写回前校验）
            ├── 启动 / 复用 backend/main.py（FastAPI :19800）
            ├── Word COM 自动化（所有 COM 调用固定在主线程）
            ├── 系统全局热键（RegisterHotKey + 独立消息窗口）
            ├── 网络请求在后台线程执行，结果回主线程队列
            └── tkinter 对话框（作品库、角色卡、大纲）

backend/
  main.py             FastAPI 入口与 API 路由
  studio.py           规划、起草、审校、取消任务与输出校验
  studio_memory.py    从当前文档检索带章节和段号的前文
  deepseek_client.py  DeepSeek 封装（流式、超时、429/5xx 重试）
  prompt_builder.py   润色/改写/续写/大纲/角色卡/概要/连贯性提示词
  summary_manager.py  分块提取、增量合并、作品库 CRUD、连贯性检查
  memory_manager.py   章节记忆、当前状态、本地 BM25 检索（FTS5/纯 Python）
  text_chunker.py     按段落/句子分块（兼容 Word 的 \r 段落标记）
  database.py         SQLite（summaries / style_tags / doc_state / chapter_memory / story_state / memory_chunks）
  config.py           API Key 加密存储与配置
  utils.py            JSON 容错解析、换行规范化
  version.py          版本号（启动器据此判断是否复用后台）
  tests/              离线单元测试
```

## 测试

```bash
cd backend
venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试不访问真实 AI 服务，覆盖走向去重、取消与重试、审校证据、写入位置保护、文档风格隔离、分块、JSON 解析、概要、角色卡、章节记忆、本地检索和启动器纯函数。

## 常见问题

**启动后没有反应**

查看 `logs/word_ai.log` 与 `logs/backend.log`。若提示旧版后台仍在运行，请先用 `Ctrl+Alt+Q` 退出旧版 WordAI，再重新启动。

**快捷键无效**

可能被其他软件占用。`Ctrl+Alt+H` 的帮助窗口会列出注册失败的快捷键；日志中也有记录。

**自动更新没有触发**

需要先按 `Ctrl+Shift+G` 生成过一次概要（旧版概要缺少覆盖位置信息），并且文档已保存、新增字数达到阈值。

**润色/续写提示 API Key 无效**

在 **更多 → 设置 API Key** 中重新设置，或按 `Ctrl+Alt+K`。

## 依赖

- Python 3.11 / 3.12
- Microsoft Word（Windows）
- DeepSeek API Key（或兼容 OpenAI 格式的服务）

## 设计参考

故事记忆层参考了以下开源项目的思路（仅借鉴设计，未复制代码）：

| 项目 | 借鉴点 |
|------|--------|
| [mem0ai/mem0](https://github.com/mem0ai/mem0) | 事实抽取、检索、可编辑记忆 |
| [letta-ai/letta](https://github.com/letta-ai/letta) | 核心状态 / 归档记忆 / 按需召回的分层结构 |
| [HKUDS/LightRAG](https://github.com/HKUDS/LightRAG) | 实体关系 + 多级摘要 + 混合检索 |
| [microsoft/graphrag](https://github.com/microsoft/graphrag) | 人物关系图与结构化知识 |
| [SillyTavern/SillyTavern](https://github.com/SillyTavern/SillyTavern) | Character Card、World Info 按需注入 |
| [YILING0013/AI_NovelGenerator](https://github.com/YILING0013/AI_NovelGenerator) | 长篇上下文衔接与伏笔管理 |
| [PenglongHuang/chinese-novelist-skill](https://github.com/PenglongHuang/chinese-novelist-skill) | 自动校验与不合格重写 |
| [EthanYoQ/AI-Novel-Writer](https://github.com/EthanYoQ/AI-Novel-Writer) | 章节蓝图、角色/世界资料、本地全文检索 |
| [ExplosiveCoderflome/AI-Novel-Writing-Assistant](https://github.com/ExplosiveCoderflome/AI-Novel-Writing-Assistant) | 角色库、世界手册、章节状态、RAG |
| [THUDM/LongWriter](https://github.com/THUDM/LongWriter) | 长文先规划后写作 |

## License

MIT
