# 贡献指南

感谢你愿意改进这个项目。它是个人维护的本地工具，优先保证「数据可追溯、不瞎编、不碰游戏进程」。

## 开发环境

- Windows 10/11
- Python 3.11+
- 主程序没有运行时第三方依赖
- 可选：`pip install -r requirements-dev.txt`（浏览器级检查、占位头像、PyInstaller）

## 本地运行

```powershell
python -m app --port 8787
# 或
.\.venv\Scripts\python.exe -m app --port 8787
```

`data/` 是本机个人数据目录，不要提交；首次运行会创建它。

## 提交前检查

```powershell
python -m compileall -q app tools run_app.py
node --check web/app.js
python tools\smoke_test.py http://127.0.0.1:8787
```

`smoke_test.py` 需要服务已经启动。涉及原学家的改动建议再跑：

```powershell
python tools\eval_qa_direct.py
python tools\eval_qa_ext.py
```

## 不要提交

- `data/`（数据库、游戏文本、头像、抽卡记录、日志、缓存、API Key）
- `build/`、`dist/`、`tmp/`、`.venv/`
- 任何真实 Key、UID、带个人信息的截图

## 代码风格

- 后端保持 Python 标准库实现，避免为了小功能引入重依赖
- 前端是原生 HTML/CSS/JS，不引入构建步骤
- 注释/文档用中文，变量名用英文
- 新增数据来源时，同时更新 `THIRD_PARTY_NOTICES.md` 和 README

## Pull Request

1. 从 `main` 建分支
2. 一个 PR 只做一件事，说明动机、改动和验证方式
3. UI 改动附截图（注意打码 UID/Key/路径）
4. 不要 force-push 到别人的分支

## 安全问题

不要公开贴 Key、UID 或日志原文；见 [SECURITY.md](SECURITY.md)。
