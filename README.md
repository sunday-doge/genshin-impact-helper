# Genshin Impact Helper（原神助手）

本地 Web 应用，包含 **成就管理**、**攻略查询**、**原学家**、**抽卡记录** 四个模块。只读写本地文件与公开数据接口，不接触游戏进程。

> 非官方工具，与米哈游 / HoYoverse 无关。仓库只包含代码与文档，不包含游戏文本、头像、抽卡存档或 API Key；这些数据需要在本机自行生成/导入。
> 使用前请阅读 [免责声明](DISCLAIMER.md) 和 [第三方说明](THIRD_PARTY_NOTICES.md)。


## 5 分钟跑起来

- [ ] 安装 **Python 3.11+**（主程序只用标准库，不需要 pip install）
- [ ] 克隆仓库并进入目录
- [ ] 启动服务：

```powershell
git clone https://github.com/sunday-doge/genshin-impact-helper.git
cd genshin-impact-helper
python -m app --port 8787
# Windows 也可以双击 start.cmd / 启动.bat
```

- [ ] 浏览器打开 `http://127.0.0.1:8787/`（默认会自动打开）
- [ ] 成就：首次启动会自动拉取 Yatta 目录；在「数据」导入 cocogoat / UIAF 进度
- [ ] AI 功能：把 `settings.example.json` 复制成 `data/settings.json` 并填 DeepSeek Key，或在「数据 → AI 设置」里填
- [ ] 原学家：按「数据需要本机生成」准备 `data/lore.db`
- [ ] 抽卡：游戏内打开一次「祈愿 → 历史记录」，再点「从本机导入」

停止：命令行 `Ctrl+C`；用 `启动.bat` 起的可以双击 `停止.bat`。

配置模板见根目录 `settings.example.json`：复制为 `data/settings.json`，填入 DeepSeek API Key 即可使用 AI 功能（也可以启动后在「数据 → AI 设置」里填）。

### 数据需要本机生成

仓库不附带 `data/`。首次使用按模块准备：

- 成就：启动时自动拉取 Yatta 目录；进度从 cocogoat/UIAF 导入
- 攻略：需要 `data/knowledge.json`，运行 `python tools/import_genshin_db.py`（先把 genshin-db 的 `data.min.json` 放到 `data/`）
- 原学家：需要 `data/lore.db`，运行 `python tools/build_lore.py`（详见下文章节，需要先准备文本源）
- 抽卡：在游戏里打开祈愿历史后点「从本机导入」，或导入 UIGF

开发/打包依赖见 `requirements-dev.txt`（浏览器级检查、占位头像、PyInstaller）。

可选参数：

- `--refresh` 强制重新拉取成就目录
- `--port 9000` 换端口
- `--no-browser` 不自动开浏览器

## 功能

### 成就

- **总览**：完成度环形图、已完成/未完成、版本进度、分类进度、最近完成、最新版本成就
- **成就列表**：左侧分类栏（每类显示完成数）+ 树形列表；多阶段成就折叠成一行，展开后逐阶段查看与标记
- **隐藏已完成**：一键只看未完成；另有版本筛选、关键词搜索、按版本/时间/名称排序
- **手动标记**：单阶段「标记完成」、组行「全部完成」、详情页按钮三种粒度
- **详情**：描述、奖励、同一成就的其他阶段、完成时间、一键搜索攻略
- **版本**：每个版本的完成率卡片，点击直接筛出该版本成就
- **数据**：导入进度（cocogoat / UIAF）、刷新目录、查看数据来源
- **分享图**：一键生成 1200×630 的进度卡片 PNG

> 统计口径：多阶段成就在游戏内是独立成就，拆平后共 1909 条（已排除客户端中不存在的 84517）。

### 攻略（含可选的圣遗物评分）

- **主力用途是查攻略**：选角色即显示已保存的攻略（定位、主词条、套装、武器、参考面板、要点）；没有就点「刷新攻略」让模型生成
- **圣遗物评分是可选项**：展开「圣遗物评分（可选）」才出现 5 个部位表单，套装和副词条都可以留空，只填想算的部位
- 表单录入：角色 + 5 个部位（套装、主词条、星级、等级、最多 4 条副词条），每次一套
- 角色和套装都是**可搜索单选**：输入关键字过滤、回车或点击选中，也允许直接输入自定义值
- **本地资料库**：`data/knowledge.json`（来自 npm 包 genshin-db，MIT），包含 126 个角色的天赋/被动、254 把武器的精炼被动、63 套圣遗物套装效果
- **在线更新**：「数据 → 资料库」里点「检查更新 / 更新资料库」，直接从 registry.npmjs.org 下载最新包并重建（约 20 秒，无需 npm）
- 生成攻略时把这名角色的真实天赋 + 同类型 4★ 以上武器 + 五星套装效果一起发给模型，武器与套装只能从给定列表里选，避免编造
- 分析时再结合本地评分（词条数 / CV / 分部位得分）给出短板与替换优先级
- 输出包含：定位、主词条、推荐套装、推荐武器（S/A/B + 理由）、词条权重、参考面板、要点
- API Key 在「数据 → AI 设置」里填写，只存本机 `data/settings.json`
- **推理强度**（对应官方 `reasoning_effort`）：关闭 / 低 / 高 / 最高四档，默认关闭；关闭时一次攻略约 7~8 秒、5 把武器；低约 29 秒、7 把；最高约 87 秒、10 把且机制说明更细
- **输出预算**：DeepSeek 的 `max_tokens` 上限是 384K（393216），输入+输出受上下文总长限制；本工具默认非思考 2000、思考 16000（`max` 档自动抬到 32000），可在「数据 → AI 设置」里调整（自动 clamp 到上限）

资料库更新（命令行方式，等价于界面按钮）：

```powershell
python tools\import_genshin_db.py   # 需要先把 data.min.json 放到 data/ 下
```

### 原学家

- **检索**：角色语音、角色故事、任务剧情、书籍、武器故事、圣遗物故事、地理志、角色介绍，共 7900+ 条；支持关键词 + 类别筛选，点击查看全文
- **原学家**（默认 tab）：模型自主检索——通过 search_lore / read_doc / search_notes 工具自己决定搜什么、读哪篇，最多 8 轮后基于读到的正文回答；失败自动退回普通检索（规划 + 多路检索）
- **内部索引（仅模型可见）**：模型回答后自动把定义/关系/结论沉淀成 120 字以内的索引条目（同名跳过），下次会先查索引；没有 UI 入口，不对用户展示，再把片段交给 DeepSeek 回答；答案按 Markdown 渲染，带 [1][2] 引用，可点开原文
- **关系网**：复刻 ties.catforest.dev/genshin——角色头像圆环 + 左栏名册；点一个人看他说起过谁，点第二个人对读双方原话（头像本地缓存于 data/avatars）
- **检索资料 / 社区观点（B 站）**：模块用 tab 切换；社区观点可搜 UP 主考据视频，提问时勾选「参考 B 站观点」会把视频作为「玩家推测」一起给模型（引用标 [V1]），并要求与官方设定分开表述
- **数据**：`data/lore.db`（SQLite），由 `python tools/build_lore.py` 生成
  - 角色语音 / 武器故事 / 圣遗物故事 / 地理志 / 角色介绍：来自 npm 包 genshin-db（MIT）
  - 角色故事 / 书籍：来自 BWIKI（`tools/import_bwiki.py`，用浏览器会话抓取公开页面，请遵守 BWIKI 的使用条款；书籍解析 `{{书籍}}` 模板，按卷拆出 300 卷）
  - 任务剧情：来自 BWIKI 的 `==任务剧情==` 段落（`tools/import_bwiki_quests.py`），抓取前请确认来源站点条款，已抓魔神 235、传说 355、活动 131、世界 312，合并去重后 919 个任务；世界任务页是系列壳，脚本会自动跟到「详细任务内容」链接的详情页
  - 客户端解包方案已移除（导出内容加密、缺密钥），全部文本改为 BWIKI 抓取
  - 「数据」页提供「更新文本」按钮：后台依次跑 角色故事/书籍 → 任务剧情 → 重建 lore.db，带进度条

### 抽卡

- 导入 UIGF（v2 / v3 / v4）抽卡记录，本地去重，不上传
- **从本机导入**：游戏里打开一次「祈愿」→「历史记录」，再点「从本机导入」；工具从
  `%USERPROFILE%\AppData\LocalLow\miHoYo\原神\output_log.txt`（及 `.last`、`Player.log`）里提取带 authkey 的
  `getGachaLog` 链接，分页拉取五个池子并转成 UIGF
  - 不读游戏内存、不需要账号密码；链接会过期，失效时回游戏重开一次历史记录即可
  - 解析在 `app/gacha_import.py`，也可用 `POST /api/wishes/import-local {"url": "..."}` 手动指定链接
- 按卡池统计：总抽数、五星数、平均出金、当前垫抽
- 五星记录表：时间、名称、卡池、抽数、UP / 歪（按常驻池名单启发式判断）
- 每月抽数柱状图

## 数据

| 数据 | 来源 |
| --- | --- |
| 成就目录（名称/描述/奖励/分类/版本） | `https://gi.yatta.moe/api/v2/CHS/achievement`，每条自带版本号 |
| 成就进度 | cocogoat 存档（`achievement2`）、浏览器 localStorage 全量导出、UIAF |
| 游戏版本 | 读取客户端 `config.ini` |

`data/` 下的文件都是本机个人数据，已在 `.gitignore` 中排除：包括数据库、游戏文本、头像、抽卡记录、API Key、运行日志和缓存。

## 目录

```
app/          后端（仅标准库：http.server + sqlite3）
  catalog.py    成就目录抓取 / 缓存 / 入库
  importers.py  cocogoat 与 UIAF 导入
  api.py        成就查询与动作
  server.py     HTTP 路由、静态托管
web/          前端（原生 HTML/CSS/JS，无构建）
docs/         开发说明、测评与数据分析文档
data/         SQLite 数据库、目录缓存、个人导出（本机生成，不提交）
tools/        导入、构建、测评和运维脚本
```

## 已知边界

- 目录接口为第三方社区数据（Yatta），版本以 `version` 字段为准；客户端 `config.ini` 的版本仅用于展示。
- 「隐藏成就」：数据源没有 `isShow` 字段，无法可靠区分；工具收录了全部成就（含隐藏成就），每条都带描述、阶段与攻略搜索入口，不臆造标记。

## 验证

```powershell
python -m app --port 8787        # 启动服务
python tools\smoke_test.py       # 只读接口检查，全部通过后退出码为 0

# 需要 .venv（websocket-client）的浏览器级检查
.venv\Scripts\python.exe tools\screenshot.py http://127.0.0.1:8787/ tmp\shots
.venv\Scripts\python.exe tools\e2e_check.py http://127.0.0.1:8787/ tmp\dl
```

## 打包成 exe

```
python tools/build_exe.py
```

产物 `dist/原神助手.exe`（约 57 MB，单文件）：

- 首次运行会在 exe 同目录创建 `data/`，把内置资料（lore.db、app.db、头像等，约 78 MB）复制出来；exe 所在目录不可写时改用 `%LOCALAPPDATA%\GenshinHelper\data`
- 单文件启动时会解压到临时目录，首次启动约 2~5 秒
- **不包含 API Key**：首次使用请在「数据」页填写 DeepSeek Key（保存在 data/settings.json）
- 控制台窗口关闭即停止本地服务；浏览器会自动打开 `http://127.0.0.1:8787/`
- 如果 Windows Defender 误报，需要手动允许

## 原学家模型

「数据 → AI 设置」里可以单独给原学家选模型（默认跟随全局 `deepseek-flash`）和「开启思考」。回归测试：`python tools/eval_qa.py agent`。

## 原学家测评

- 基础 10 题：`python tools/eval_qa.py agent`（HTTP）或 `python tools/eval_qa_direct.py`（进程内）
- 扩展 13 题（任务文本 / 书籍 / 跨任务逻辑）：`python tools/eval_qa_ext.py`
- 结果与分析见 [docs/原学家测评.md](docs/原学家测评.md)

## B 站内容过滤

社区观点只保留原神游戏区的剧情/考据内容：过滤广告、其他游戏、攻略实况、音乐混剪手书，并按关键词覆盖与播放量排序。见 `app/bili.py`。

## 原学家流式输出与统计

- 提问走 `POST /api/lore/ask/stream`，前端逐字渲染，并显示「搜索/读取」进度
- 每次问答记录到 `data/lore-stats.jsonl`，用 `python tools/lore_stats.py` 查看回退率/耗时

## 原学家近期增强

- 多轮追问：会话保留最近 3 轮，支持「那若陀呢」这类指代
- 答案核对：回答后逐句检查无依据断言并标注
- 最近问答：本地保存最近 50 条，可重新打开
- 高频缓存：相同问题 24 小时内直接返回，资料更新自动失效
- 语料去重：构建期自动去重；单角色/单任务可增量更新（`tools/update_lore_incremental.py`）

## 成本与日志

- 每次问答记录 token、模型调用次数、费用到 `data/lore-stats.jsonl`
- 原学家页「日志」弹窗查看汇总与明细，回答下方显示本次消耗
- 默认原学家模型跟随全局 `deepseek-flash`；设置里可开/关逐句核对
- 详见 [docs/成本与日志.md](docs/成本与日志.md)

## 启动与优化（2026-11-15）

- 双击 `启动.bat` 后台启动并打开浏览器；`停止.bat` 关闭
- 开机自启：`python tools/setup_autostart.py`（加 `--desktop` 同时建桌面快捷方式，`--remove` 删除）
- 原学家工具栏新增「快速模式」：跳过规划/重排/逐句核对，实测 2~3 秒出答案；偏好会记住
- 回答下方可点 👍/👎，反馈写入 `data/lore-feedback.jsonl`，日志弹窗显示好评/差评统计

## 抽卡导入

- 「抽卡 → 从本机导入」会读取游戏日志里的祈愿链接并分页拉取全部记录
- 兼容旧版 `getGachaLog` 链接和新版 webview 祈愿页面（7.x）
- 打开游戏「祈愿 → 历史记录」停留几秒，再回工具点击即可

## 抽卡分析

- 每个卡池显示当前垫抽、距软/硬保底、期望剩余抽数、N 抽内出金概率与 UP 概率
- 欧非分析：五星率、平均/中位出金、50/50 与 75/25 胜率、出金分布、折合原石
- 预测为概率估算，不构成抽卡建议；详见 [docs/抽卡分析与预测.md](docs/抽卡分析与预测.md)

## 许可

- 代码：[MIT](LICENSE)
- 第三方数据/依赖：[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
- 安全与密钥：[SECURITY.md](SECURITY.md)
