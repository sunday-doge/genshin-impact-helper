# 第三方内容与许可

本项目代码以 MIT 许可发布（见 `LICENSE`）。仓库不附带游戏文本、游戏图片、抽卡存档或 API Key；以下内容涉及第三方，使用时请遵守各自的条款。

## 运行时数据来源

| 来源 | 用途 | 说明 |
| --- | --- | --- |
| [genshin-db](https://github.com/theBowja/genshin-db) | 角色天赋、武器、圣遗物资料 | MIT；`data/knowledge.json` 由本地脚本生成，不随仓库分发 |
| [Yatta](https://gi.yatta.moe/) | 成就目录、角色/圣遗物元数据、头像 | 社区数据接口；运行时由用户自行请求，不随仓库分发 |
| [BWIKI](https://wiki.biligame.com/ys/) | 角色故事、书籍、任务剧情 | 社区 Wiki 文本；抓取脚本仅供个人学习，请遵守站点条款 |
| [DeepSeek API](https://api-docs.deepseek.com/) | 攻略生成、原学家问答 | 需要自己的 API Key；使用受 DeepSeek 服务条款约束 |
| Bilibili 搜索接口 | 社区观点 | 只读取公开搜索结果，不下载视频 |

## 开发与打包依赖

以下依赖不参与运行时，只在开发/测试/打包时使用：

- [websocket-client](https://github.com/websocket-client/websocket-client) — Apache-2.0（浏览器级端到端检查）
- [Pillow](https://python-pillow.org/) — HPND（占位头像工具）
- [PyInstaller](https://pyinstaller.org/) — GPL-2.0-or-later（含 bootloader 例外），只用于构建 exe

## 游戏内容与商标

《原神》及其角色、名称、图像、文本、音频等知识产权归米哈游 / HoYoverse 所有。

- 本项目是非官方工具，与米哈游 / HoYoverse 没有关联，也未获得其授权或背书
- 仓库不包含游戏安装文件、解包资源、游戏文本库或头像文件
- 通过本工具抓取的文本/数据仅供个人学习研究，请勿再分发

如果权利人认为某处内容不当，请通过仓库 Issue 联系，我们会尽快处理。
