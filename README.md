<div align="center">

# 广财校园工具箱

**放在每个财宝电脑里的便捷工具箱。**

查水电、低电预警、自动登录校园网.....

[![版本](https://img.shields.io/github/v/release/cd233ljx/gdufe-campus-balance?color=007B65)](https://github.com/cd233ljx/gdufe-campus-balance/releases/latest)
![平台](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D4)
[![许可证](https://img.shields.io/badge/license-Apache%202.0-607380)](LICENSE)

[下载最新版](https://github.com/cd233ljx/gdufe-campus-balance/releases/latest) · [快速上手](#下载与使用) · [反馈问题](https://github.com/cd233ljx/gdufe-campus-balance/issues)

</div>

## 能力总览

面向广东财经大学同学的 Windows 桌面工具。当前提供水电监控、校园卡概览和校园网自动登录，后续会继续加入实用的校园功能.......

| 工具 | 能帮你做什么 | 入口 |
| --- | --- | --- |
| **宿舍水电** | 查看电量、自来水与力王热水余额，每 30 分钟自动查询 | 首页 |
| **用电趋势** | 本地绘制电量曲线，统计近期日均下降，预测未来 1 / 3 天余额和近期提醒线到达时间 | 首页「用电趋势」 |
| **低额提醒** | Windows 通知与 QQ 邮件告警，同一低额周期只提醒一次 | 设置 |
| **校园网** | 检测网络、自动登录、掉线后尝试重连 | 概览 / 校园网 |
| **校园卡** | 按需查看账户余额、挂失与冻结状态、有效期 | 校园卡 |
| **查询记录** | 按日期和余额项目筛选本机记录与余额变化，保留最近 365 天 | 查询记录 |

## 页面预览

以下截图使用示例数据。

![工具箱首页：水电余额、校园网开关与常用入口](docs/images/dashboard.png)

<table>
<tr><td align="center"><b>校园网设置</b></td><td align="center"><b>校园卡概览</b></td></tr>
<tr><td width="50%"><img src="docs/images/network-settings.png" alt="校园网账号与自动登录设置"></td><td width="50%"><img src="docs/images/campus-card.png" alt="校园卡余额、状态与有效期"></td></tr>
</table>

![查询历史：日期、余额项目筛选与分页](docs/images/query-history.png)

> 特别声明：本项目由个人维护，与学校及校园卡平台无隶属关系。

## 下载与使用

前往 [Releases](https://github.com/cd233ljx/gdufe-campus-balance/releases/latest)，下载 `gdufe-campus-balance-v<版本号>-windows-x64-setup.exe`，双击打开中文安装向导。

1. 首次打开时会显示示例数据。点击左下角「连接校园卡」，在学校页面登录，再选择查询项目和宿舍。
2. 在「设置」中调整余额提醒、开机自启和邮箱，在「校园网」中独立设置自动登录。
3. 关闭窗口后程序留在托盘。右键托盘图标可以退出并停止监控。安装版可在「设置 → 检查更新」中获取新版本。

从 0.5.x 安装版升级时，先退出旧版再覆盖安装，原来的本机数据目录保持不变。便携版的数据在程序旁的 `data` 目录。改用安装版时，请在同一 Windows 用户下退出程序，备份原目录后将其复制到尚无数据的 `%LOCALAPPDATA%\GDUFE Campus Balance\data`，不要覆盖已有配置。新版会把旧校园网配置迁移到 Windows 用户加密存储。

友情链接：https://www.utopiacd.online/


## 特色功能：QQ 邮箱告警

在「设置 → QQ 邮箱提醒」中绑定邮箱。绑定时会发送测试邮件。
只需填写自己的 `@qq.com` 邮箱和 SMTP 授权码
在 QQ 邮箱网页版的设置中找到 POP3/IMAP/SMTP 服务，开启 SMTP 并生成授权码
- 授权码不是 QQ 登录密码！！！


## 运行条件

- Windows 10/11 x64；已在 Windows 11 验证，Windows 10 尚未实测。
- 已安装 Microsoft Edge WebView2 运行时，以及 Edge 或 Chrome，能正常访问学校认证及校园卡平台。
- 电脑开机、联网且程序运行时才能查询


## 从源码运行

桌面端采用 Tauri 2、Vue 3 和 Rust，校园查询与本地存储复用 Python 服务。需要 Windows x64、Python 3.13、Node.js 22.12+、pnpm 10、Rust stable 和对应的 Windows C++ 编译工具。开发环境与正式版的数据目录隔离。

```powershell
py -3.13 -m venv .venv-windows
.\.venv-windows\Scripts\python.exe -m pip install --require-hashes -r requirements.lock
cd desktop-tauri
pnpm install --frozen-lockfile
pnpm desktop
```

仅预览前端时，可在 `desktop-tauri` 目录运行 `pnpm dev`，浏览器模式使用示例数据。

## 测试与打包

在仓库根目录运行以下命令。打包需要 Inno Setup 6、PyInstaller 和已安装的前端依赖。发布脚本仅接受与当前干净提交一致的构建。

```powershell
.\.venv-windows\Scripts\python.exe -m unittest discover -s tests -v
.\windows\build-installer.cmd
.\.venv-windows\Scripts\python.exe windows\release.py
```

```powershell
.\.venv-windows\Scripts\python.exe windows\build_installer.py --skip-freeze --test-product
.\.venv-windows\Scripts\python.exe windows\test_installer.py
```
## 仓库结构

```text
desktop-tauri/       Vue 界面、Tauri 托盘与通知、Rust 主进程、Python 本地服务入口
cardsclaim/          校园接口、水电监控、校园网重连、校园卡概览、数据存储和旧版界面
tests/               测试
windows/             源码启动、构建、许可收集与发布脚本
requirements.lock   
```

## 许可证

Copyright 2026 CardsClaim contributors. 项目采用 [Apache License 2.0](LICENSE)。第三方依赖保留各自许可证，打包版随附 `THIRD-PARTY-LICENSES`。
