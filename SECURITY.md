# 安全说明

## 支持范围

- 当前维护分支：`main`
- 平台：Windows（启动脚本、游戏路径和日志读取依赖 Windows）
- 运行方式：本地服务，默认只监听 `127.0.0.1:8787`

## 报告问题

请不要在公开 Issue 里贴 API Key、抽卡 UID、日志原文或完整 `data/settings.json`。

- 安全相关问题：使用 GitHub 的 **Security → Report a vulnerability**（Security Advisory）
- 普通 Bug：使用 Issue 模板，并对截图/日志中的 UID、Key、路径打码

## 敏感数据说明

- DeepSeek API Key 只保存在本机 `data/settings.json`，不会提交到仓库
- `data/` 下还有抽卡记录、成就进度、问答日志、反馈和缓存，`.gitignore` 已整体排除
- 原学家的问答日志会记录问题、耗时、token 和费用，可能包含你问过的内容
- 服务只监听本机回环地址；不要把 8787 端口映射到公网，目前没有登录/鉴权

## 如果 Key 泄露

1. 立即到 DeepSeek 控制台吊销/轮换 Key
2. 删除仓库中的相关文件并清理 Git 历史（不只是新增一次删除提交）
3. 检查账单和调用记录

## 仓库保护

- 建议在 GitHub 开启 **Secret scanning** 和 **Push protection**
- 提交前可以自查：

```powershell
git grep -n -E "sk-[A-Za-z0-9]{10,}|D:\\\\mhy|C:\\\\Users"
```
